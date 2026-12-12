"""
No N+1 queries on list endpoints.

Each list endpoint is requested with a few rows and then with many more
rows. The number of SQL queries must stay the same: related objects come
from select_related / prefetch_related, never one query per row.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.billing.models import Plan
from apps.invoices.models import Invoice, InvoiceItem, Payment
from apps.notifications.models import Notification
from apps.tenants.models import Invitation, Membership, Organization
from apps.usage.models import ApiKey


class ListQueryCountTests(APITestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner@example.com", password="TestPassword123"
        )
        self.org = Organization.objects.create(
            name="Org", slug="org", billing_email="billing@example.com"
        )
        Membership.objects.create(
            user=self.owner, organization=self.org, role=Membership.Role.OWNER
        )
        self.client.force_authenticate(self.owner)
        self.counter = 0

    # --- row factories: each call adds `n` rows with their relations ---

    def _user(self):
        self.counter += 1
        return User.objects.create_user(
            email=f"u{self.counter}@example.com", password="TestPassword123"
        )

    def add_audit(self, n):
        for _ in range(n):
            AuditLog.objects.create(
                organization=self.org, user=self._user(), action="X"
            )

    def add_notifications(self, n):
        for i in range(n):
            Notification.objects.create(
                user=self.owner,
                organization=self.org,
                notification_type=Notification.NotificationType.PAYMENT_SUCCESS,
                title=f"T{i}",
                message="m",
            )

    def add_invoices(self, n):
        for _ in range(n):
            self.counter += 1
            invoice = Invoice.objects.create(
                organization=self.org,
                invoice_number=f"INV-{self.counter:06d}",
                issue_date=date.today(),
                due_date=date.today() + timedelta(days=7),
                subtotal=Decimal("20.00"),
                tax=Decimal("0.00"),
                total=Decimal("20.00"),
                billing_email="c@example.com",
            )
            for _item in range(2):
                InvoiceItem.objects.create(
                    invoice=invoice,
                    description="Item",
                    quantity=Decimal("1"),
                    unit_price=Decimal("10.00"),
                    amount=Decimal("10.00"),
                )

    def add_payments(self, n):
        self.add_invoices(n)
        for invoice in Invoice.objects.filter(payments__isnull=True):
            Payment.objects.create(
                organization=self.org,
                invoice=invoice,
                amount=Decimal("20.00"),
                method=Payment.Method.MANUAL,
                recorded_by=self._user(),
                paid_at=timezone.now(),
            )

    def add_api_keys(self, n):
        for i in range(n):
            ApiKey.create_key(
                organization=self.org, name=f"k{i}", created_by=self._user()
            )

    def add_members(self, n):
        for _ in range(n):
            Membership.objects.create(
                user=self._user(),
                organization=self.org,
                role=Membership.Role.MEMBER,
            )

    def add_invitations(self, n):
        for _ in range(n):
            self.counter += 1
            Invitation.create_invitation(
                organization=self.org,
                email=f"invite{self.counter}@example.com",
                role=Membership.Role.MEMBER,
                invited_by=self._user(),
            )

    def add_plans(self, n):
        for _ in range(n):
            self.counter += 1
            Plan.objects.create(
                code=f"P{self.counter}", name=f"Plan {self.counter}"
            )

    def queries_for(self, url):
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return len(ctx.captured_queries)

    def test_list_endpoints_have_constant_query_counts(self):
        org = {"organization_id": self.org.id}
        cases = [
            ("audit-log-list", org, self.add_audit),
            ("notification-list", org, self.add_notifications),
            ("invoice-list-create", org, self.add_invoices),
            ("payment-list", org, self.add_payments),
            ("api-key-list", org, self.add_api_keys),
            ("organization-members", org, self.add_members),
            ("organization-invitation-create", org, self.add_invitations),
            ("billing-plans", {}, self.add_plans),
        ]

        for name, kwargs, add_rows in cases:
            with self.subTest(endpoint=name):
                url = reverse(name, kwargs=kwargs)

                add_rows(2)
                few = self.queries_for(url)

                add_rows(8)
                many = self.queries_for(url)

                self.assertEqual(
                    few,
                    many,
                    f"{name}: {few} queries for a few rows but {many} "
                    "for more rows (N+1)",
                )
