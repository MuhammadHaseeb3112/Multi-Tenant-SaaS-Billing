from django.contrib import admin, messages
from django.utils.text import Truncator

from .models import WebhookEvent


class WebhookStatusFilter(admin.SimpleListFilter):
    title = "status"
    parameter_name = "status"

    def lookups(self, request, model_admin):
        return [
            ("failed", "Failed"),
            ("pending", "Pending"),
            ("processed", "Processed"),
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if value == "failed":
            return queryset.filter(processed=False).exclude(error_message="")
        if value == "pending":
            return queryset.filter(processed=False, error_message="")
        if value == "processed":
            return queryset.filter(processed=True)
        return queryset


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    """
    Read-only view of the Stripe events this app received.

    Events are Stripe's record, so they cannot be added, edited or
    deleted here. Failed events can be replayed from their saved payload.
    """

    list_display = (
        "stripe_event_id",
        "event_type",
        "status",
        "short_error",
        "created_at",
        "processed_at",
    )
    list_filter = (WebhookStatusFilter, "event_type")
    search_fields = ("stripe_event_id", "error_message")
    date_hierarchy = "created_at"
    actions = ["replay_failed_events"]
    readonly_fields = (
        "id",
        "stripe_event_id",
        "event_type",
        "processed",
        "error_message",
        "payload",
        "created_at",
        "processed_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Status")
    def status(self, obj):
        if obj.processed:
            return "Processed"
        if obj.error_message:
            return "Failed"
        return "Pending"

    @admin.display(description="Error")
    def short_error(self, obj):
        return Truncator(obj.error_message).chars(80)

    @admin.action(
        description="Replay selected failed events",
        permissions=["change"],
    )
    def replay_failed_events(self, request, queryset):
        # Imported here to avoid a circular import at admin load time.
        from .views import StripeWebhookView

        view = StripeWebhookView()
        replayed = skipped = failed = 0

        for webhook_event in queryset:
            if webhook_event.processed:
                skipped += 1
                continue
            try:
                result = view.process_stored_event(webhook_event)
            except Exception as exc:
                failed += 1
                self.message_user(
                    request,
                    f"{webhook_event.stripe_event_id} failed again: {exc}",
                    level=messages.ERROR,
                )
                continue
            if result == view.ALREADY_PROCESSED:
                skipped += 1
            else:
                replayed += 1

        if replayed:
            self.message_user(
                request,
                f"Replayed {replayed} event(s).",
                level=messages.SUCCESS,
            )
        if skipped:
            self.message_user(
                request,
                f"Skipped {skipped} event(s) that were already processed.",
                level=messages.INFO,
            )
        if not (replayed or skipped or failed):
            self.message_user(request, "No events selected.", level=messages.WARNING)
