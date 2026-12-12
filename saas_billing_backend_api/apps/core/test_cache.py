"""Response cache: hits, and invalidation on every kind of write."""

from datetime import date, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.billing.models import Plan
from apps.invoices.models import Invoice
from apps.tenants.models import Membership, Organization


class ResponseCacheTests(APITestCase):

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            email="o@example.com", password="TestPassword123"
        )
        self.org = Organization.objects.create(
            name="Org", slug="org", billing_email="b@example.com"
        )
        Membership.objects.create(
            user=self.user, organization=self.org, role=Membership.Role.OWNER
        )
        self.client.force_authenticate(self.user)
        self.org_kwargs = {"organization_id": self.org.id}

    def make_invoice(self, number, status=Invoice.Status.DRAFT):
        return Invoice.objects.create(
            organization=self.org,
            invoice_number=number,
            issue_date=date.today(),
            due_date=date.today() + timedelta(days=7),
            subtotal=Decimal("10.00"),
            tax=Decimal("0.00"),
            total=Decimal("10.00"),
            billing_email="c@example.com",
            status=status,
        )

    def test_second_request_is_a_cache_hit(self):
        url = reverse("billing-plans")

        first = self.client.get(url)
        second = self.client.get(url)

        self.assertEqual(first["X-Cache"], "MISS")
        self.assertEqual(second["X-Cache"], "HIT")
        self.assertEqual(first.data, second.data)
        self.assertEqual(second["X-Total-Count"], first["X-Total-Count"])

    def test_new_plan_invalidates_the_plan_list(self):
        url = reverse("billing-plans")
        self.client.get(url)

        Plan.objects.create(code="NEW", name="New plan")
        response = self.client.get(url)

        self.assertEqual(response["X-Cache"], "MISS")
        self.assertIn("NEW", [plan["code"] for plan in response.data])

    def test_new_invoice_invalidates_the_summary(self):
        url = reverse("invoice-summary", kwargs=self.org_kwargs)
        self.assertEqual(self.client.get(url).data["total"], 0)

        self.make_invoice("INV-000001")

        self.assertEqual(self.client.get(url).data["total"], 1)

    def test_status_change_invalidates_the_analytics_overview(self):
        url = reverse("analytics-overview", kwargs=self.org_kwargs)
        invoice = self.make_invoice("INV-000001", Invoice.Status.OPEN)
        before = self.client.get(url).data

        invoice.status = Invoice.Status.PAID
        invoice.save()
        after = self.client.get(url)

        self.assertEqual(after["X-Cache"], "MISS")
        self.assertNotEqual(before, after.data)

    def test_organization_rename_invalidates_its_settings(self):
        url = reverse("organization-detail", kwargs=self.org_kwargs)
        self.client.get(url)

        self.org.name = "Renamed"
        self.org.save()

        self.assertEqual(self.client.get(url).data["name"], "Renamed")

    def test_other_organizations_keep_their_cache(self):
        other = Organization.objects.create(
            name="Other", slug="other", billing_email="x@example.com"
        )
        Membership.objects.create(
            user=self.user, organization=other, role=Membership.Role.OWNER
        )
        url = reverse("invoice-summary", kwargs={"organization_id": other.id})
        self.client.get(url)

        self.make_invoice("INV-000001")  # in self.org, not `other`

        self.assertEqual(self.client.get(url)["X-Cache"], "HIT")

    def test_non_members_are_never_served_the_cached_copy(self):
        url = reverse("invoice-summary", kwargs=self.org_kwargs)
        self.client.get(url)  # cached by a member

        stranger = User.objects.create_user(
            email="s@example.com", password="TestPassword123"
        )
        self.client.force_authenticate(stranger)

        self.assertEqual(self.client.get(url).status_code, 403)

    def test_invoice_list_filters_search_and_pages_in_the_database(self):
        for i in range(1, 26):
            self.make_invoice(f"INV-{i:06d}", Invoice.Status.PAID if i % 5 == 0 else Invoice.Status.DRAFT)
        url = reverse("invoice-list-create", kwargs=self.org_kwargs)

        page = self.client.get(url)
        paid = self.client.get(url + "?status=PAID")
        search = self.client.get(url + "?search=INV-000025")

        self.assertEqual(len(page.data), 20)
        self.assertEqual(page["X-Total-Count"], "25")
        self.assertEqual(paid["X-Total-Count"], "5")
        self.assertEqual([row["invoice_number"] for row in search.data], ["INV-000025"])
