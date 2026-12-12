"""
Invalidate the response cache (apps/core/cache.py) on every write.

post_save / post_delete of a model that feeds a cached response bumps the
scope of that response. Organization data also bumps "platform" (the staff
overview sums every organization).
"""

from django.db import transaction
from django.db.models.signals import post_delete, post_save

from .cache import bump_scope, org_scope


def _bump_after_commit(*scopes):
    # Now, and again after commit: a request that read the old rows while
    # the transaction was still open may have cached them under the new
    # version; the second bump drops that too.
    def bump():
        for scope in scopes:
            bump_scope(scope)

    bump()
    transaction.on_commit(bump)


def bump_organization(organization_id):
    """Call after a write the signals cannot see (QuerySet.update)."""

    _bump_after_commit(org_scope(organization_id), "platform")


def _organization_changed(sender, instance, **kwargs):
    organization_id = (
        instance.pk
        if sender._meta.model_name == "organization"
        else getattr(instance, "organization_id", None)
    )
    if organization_id:
        bump_organization(organization_id)


def _invoice_item_changed(sender, instance, **kwargs):
    from apps.invoices.models import Invoice

    organization_id = (
        Invoice.objects.filter(pk=instance.invoice_id)
        .values_list("organization_id", flat=True)
        .first()
    )
    if organization_id:
        bump_organization(organization_id)


def _plan_changed(sender, instance, **kwargs):
    # Plans appear in every subscription response too: drop everything.
    _bump_after_commit("plans", "platform", "all")


def connect():
    from apps.billing.models import Plan, Subscription
    from apps.invoices.models import (
        CreditNote,
        Invoice,
        InvoiceItem,
        Payment,
        Refund,
    )
    from apps.tenants.models import Organization

    for model in (Organization, Subscription, Invoice, Payment, Refund, CreditNote):
        for signal in (post_save, post_delete):
            signal.connect(
                _organization_changed,
                sender=model,
                dispatch_uid=f"cache-{model._meta.label_lower}-{signal}",
            )

    for signal in (post_save, post_delete):
        signal.connect(
            _invoice_item_changed,
            sender=InvoiceItem,
            dispatch_uid=f"cache-invoiceitem-{signal}",
        )

    for signal in (post_save, post_delete):
        signal.connect(
            _plan_changed,
            sender=Plan,
            dispatch_uid=f"cache-plan-{signal}",
        )
