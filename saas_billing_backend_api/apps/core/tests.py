import json
import logging
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.audit.services import create_audit_log
from apps.billing.models import Plan
from apps.invoices.models import Payment
from apps.tenants.models import Membership, Organization
from apps.usage.models import ApiKey, UsageRecord

from .logging import JSONFormatter
from .middleware import RequestIDLogFilter, request_id_var


class HealthTests(APITestCase):

    def test_liveness(self):
        response = self.client.get(reverse("health"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"status": "ok"})

    def test_readiness_checks_database_and_cache(self):
        response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["checks"], {"database": "ok", "cache": "ok"}
        )

    def test_readiness_is_503_when_cache_is_down(self):
        with patch("apps.core.health.cache.set", side_effect=OSError("down")):
            response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["checks"]["cache"], "error")


class RequestIDTests(APITestCase):


    def test_ready_checks_the_broker_when_enabled(self):
        with self.settings(
            HEALTH_CHECK_BROKER=True,
            CELERY_BROKER_URL="redis://127.0.0.1:6379/0",
        ), patch("redis.Redis.ping", return_value=True):
            response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["checks"]["broker"], "ok")

    def test_ready_is_503_when_the_broker_is_down(self):
        with self.settings(
            HEALTH_CHECK_BROKER=True,
            CELERY_BROKER_URL="redis://127.0.0.1:6379/0",
        ), patch("redis.Redis.ping", side_effect=OSError("down")):
            response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["checks"]["broker"], "error")
    def test_generated_when_missing(self):
        response = self.client.get(reverse("health"))

        self.assertRegex(response["X-Request-ID"], r"^[0-9a-f]{32}$")

    def test_incoming_id_is_kept(self):
        response = self.client.get(
            reverse("health"), HTTP_X_REQUEST_ID="trace-123"
        )

        self.assertEqual(response["X-Request-ID"], "trace-123")

    def test_unsafe_incoming_id_is_replaced(self):
        response = self.client.get(
            reverse("health"), HTTP_X_REQUEST_ID="bad id\nINJECTED"
        )

        self.assertRegex(response["X-Request-ID"], r"^[0-9a-f]{32}$")

    def test_log_lines_carry_the_request_id_as_json(self):
        token = request_id_var.set("req-42")
        try:
            record = logging.LogRecord(
                "apps.test", logging.WARNING, __file__, 1, "hello %s",
                ("world",), None,
            )
            RequestIDLogFilter().filter(record)
            payload = json.loads(JSONFormatter().format(record))
        finally:
            request_id_var.reset(token)

        self.assertEqual(payload["request_id"], "req-42")
        self.assertEqual(payload["message"], "hello world")
        self.assertEqual(payload["level"], "WARNING")


class BoundedListTests(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="o@example.com", password="TestPassword123"
        )
        self.org = Organization.objects.create(
            name="Org", slug="org", billing_email="b@example.com"
        )
        Membership.objects.create(
            user=self.user, organization=self.org, role=Membership.Role.OWNER
        )
        AuditLog.objects.bulk_create(
            AuditLog(organization=self.org, action=f"ACTION_{i}")
            for i in range(120)
        )
        self.client.force_authenticate(self.user)
        self.url = reverse(
            "audit-log-list", kwargs={"organization_id": self.org.id}
        )

    def test_audit_log_returns_newest_100_by_default(self):
        response = self.client.get(self.url)

        self.assertEqual(len(response.data), 100)

    def test_limit_param_is_capped(self):
        self.assertEqual(len(self.client.get(self.url + "?limit=5").data), 5)
        self.assertEqual(
            len(self.client.get(self.url + "?limit=99999").data), 100
        )
        self.assertEqual(
            len(self.client.get(self.url + "?limit=abc").data), 100
        )

    def test_newest_first(self):
        create_audit_log(organization=self.org, action="LATEST")

        response = self.client.get(self.url + "?limit=1")

        self.assertEqual(response.data[0]["action"], "LATEST")

    def test_total_and_next_page_headers(self):
        response = self.client.get(self.url + "?limit=50")

        self.assertEqual(response["X-Total-Count"], "120")
        self.assertIn("offset=50", response["Link"])
        self.assertIn('rel="next"', response["Link"])

    def test_page_size_is_capped_too(self):
        response = self.client.get(self.url + "?page_size=999999")

        self.assertEqual(len(response.data), 100)
        self.assertEqual(response["X-Max-Page-Size"], "100")

    def test_page_and_page_size_work_like_limit_and_offset(self):
        by_offset = self.client.get(self.url + "?limit=50&offset=50").data
        by_page = self.client.get(self.url + "?page_size=50&page=2").data

        self.assertEqual(
            [row["id"] for row in by_page], [row["id"] for row in by_offset]
        )

    def test_offset_returns_the_next_page_without_overlap(self):
        first = self.client.get(self.url + "?limit=60").data
        second = self.client.get(self.url + "?limit=60&offset=60")

        ids = {row["id"] for row in first} | {
            row["id"] for row in second.data
        }
        self.assertEqual(len(ids), 120)
        self.assertNotIn("Link", second)


class ListEndpointsAreCappedTests(APITestCase):
    """Every list endpoint honours the max page size (MAX_LIMIT)."""

    def setUp(self):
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

    def test_every_list_endpoint_caps_limit(self):
        from apps.core.pagination import MAX_LIMIT

        org = {"organization_id": self.org.id}
        urls = [
            reverse("billing-plans"),
            reverse("audit-log-list", kwargs=org),
            reverse("notification-list", kwargs=org),
            reverse("invoice-list-create", kwargs=org),
            reverse("payment-list", kwargs=org),
            reverse("overage-charge-list", kwargs=org),
            reverse("api-key-list", kwargs=org),
            reverse("organization-members", kwargs=org),
            reverse("organization-invitation-create", kwargs=org),
        ]

        for url in urls:
            with self.subTest(url=url):
                for query in ("?limit=999999", "?page_size=999999"):
                    response = self.client.get(url + query)

                    self.assertEqual(response.status_code, 200)
                    self.assertIsInstance(response.data, list)
                    self.assertIn("X-Total-Count", response)
                    self.assertEqual(
                        response["X-Max-Page-Size"], str(MAX_LIMIT)
                    )
                    self.assertLessEqual(len(response.data), MAX_LIMIT)

    def test_invoice_list_pages_with_limit_and_offset(self):
        from apps.invoices.models import Invoice

        url = reverse(
            "invoice-list-create", kwargs={"organization_id": self.org.id}
        )
        from datetime import date

        for number in ("INV-000001", "INV-000002"):
            Invoice.objects.create(
                organization=self.org,
                invoice_number=number,
                issue_date=date.today(),
                due_date=date.today(),
                subtotal=Decimal("10.00"),
                tax=Decimal("0.00"),
                total=Decimal("10.00"),
                billing_email="c@example.com",
            )
        self.assertEqual(Invoice.objects.filter(organization=self.org).count(), 2)

        first = self.client.get(url + "?limit=1")
        second = self.client.get(url + "?limit=1&offset=1")

        self.assertEqual(first["X-Total-Count"], "2")
        self.assertEqual(len(first.data), 1)
        self.assertEqual(len(second.data), 1)
        self.assertNotEqual(first.data[0]["id"], second.data[0]["id"])


class AdminUrlTests(APITestCase):

    def test_admin_path_comes_from_settings(self):
        from django.conf import settings

        response = self.client.get("/" + settings.ADMIN_URL)

        # Admin index redirects to its login page.
        self.assertEqual(response.status_code, 302)

    def test_admin_url_is_normalised_under_admin_prefix(self):
        from config.settings.base import _normalise_admin_url

        self.assertEqual(_normalise_admin_url(""), "admin/")
        self.assertEqual(_normalise_admin_url("/ops-x/"), "admin/ops-x/")
        self.assertEqual(
            _normalise_admin_url("admin/ops-x"), "admin/ops-x/"
        )

    def test_command_prints_the_path(self):
        from django.conf import settings

        out = StringIO()
        call_command("admin_url", stdout=out)

        self.assertEqual(out.getvalue().strip(), "/" + settings.ADMIN_URL)


class SeedDemoTests(APITestCase):

    def setUp(self):
        # Never call Stripe from tests; individual tests override this.
        patcher = patch(
            "apps.core.management.commands.seed_demo.Command.stripe_prices",
            return_value=[],
        )
        self.stripe_prices = patcher.start()
        self.addCleanup(patcher.stop)

    def run_seed(self, *args):
        call_command("seed_demo", *args, stdout=StringIO())

    def test_creates_demo_that_can_log_in_with_each_role(self):
        self.run_seed()

        acme = Organization.objects.get(slug="acme-analytics-demo")
        roles = dict(
            Membership.objects.filter(organization=acme)
            .values_list("user__email", "role")
        )
        self.assertEqual(
            roles,
            {
                "owner@demo.com": "OWNER",
                "accountant@demo.com": "ACCOUNTANT",
                "member@demo.com": "MEMBER",
            },
        )
        payments = Payment.objects.filter(organization=acme)

        # 6 subscription payments to the platform, on platform invoices.
        platform = payments.filter(stripe_invoice_id__isnull=False)
        self.assertEqual(platform.count(), 6)
        self.assertFalse(
            platform.filter(invoice__stripe_invoice_id__isnull=True).exists()
        )

        # 9 paid customer invoices, one of them partially refunded.
        customer = payments.filter(stripe_invoice_id__isnull=True)
        self.assertEqual(customer.count(), 9)
        self.assertFalse(
            customer.filter(invoice__stripe_invoice_id__isnull=False).exists()
        )
        self.assertEqual(
            customer.filter(status=Payment.Status.PARTIALLY_REFUNDED).count(),
            1,
        )
        self.assertTrue(UsageRecord.objects.filter(organization=acme).exists())
        self.assertEqual(
            ApiKey.objects.filter(
                organization=acme, revoked_at__isnull=True
            ).count(),
            2,
        )

        response = APIClient().post(
            reverse("login"),
            {"email": "member@demo.com", "password": "DemoPass123!"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        # Demo logins are public: none of them may enter Django admin.
        demo_users = User.objects.filter(email__endswith="@demo.com")
        self.assertEqual(demo_users.count(), 3)
        self.assertFalse(
            demo_users.filter(is_staff=True).exists()
            or demo_users.filter(is_superuser=True).exists()
        )

    def test_demo_fills_the_customer_revenue_figures(self):
        self.run_seed()

        acme = Organization.objects.get(slug="acme-analytics-demo")
        client = APIClient()
        client.force_authenticate(User.objects.get(email="owner@demo.com"))

        response = client.get(
            reverse(
                "analytics-overview",
                kwargs={"organization_id": acme.id},
            )
        )

        self.assertEqual(response.status_code, 200)
        # 8840 invoiced and paid, minus the 150 refund.
        self.assertEqual(
            Decimal(str(response.data["collected_from_customers"])),
            Decimal("8690.00"),
        )
        # 6 x 29 subscription fees.
        self.assertEqual(
            Decimal(str(response.data["paid_to_platform"])),
            Decimal("174.00"),
        )
        self.assertEqual(response.data["open_invoices"]["count"], 2)

    def test_is_idempotent_and_reset_recreates(self):
        self.run_seed()
        self.run_seed()  # second run: no duplicates
        self.assertEqual(
            Organization.objects.filter(slug="acme-analytics-demo").count(), 1
        )

        self.run_seed("--reset")
        self.assertEqual(
            User.objects.filter(email__endswith="@demo.com").count(), 3
        )

    def test_reset_never_touches_real_data(self):
        real = Organization.objects.create(
            name="Real Co", slug="real-co", billing_email="x@real.com"
        )
        User.objects.create_user(email="ceo@real.com", password="x")

        self.run_seed("--reset")

        self.assertTrue(Organization.objects.filter(pk=real.pk).exists())
        self.assertTrue(User.objects.filter(email="ceo@real.com").exists())


class SeedDemoStripePriceTests(APITestCase):

    @patch(
        "apps.core.management.commands.seed_demo.Command.stripe_prices",
        return_value=[
            ("price_pro_m", "month", 2900),
            ("price_pro_y", "year", 29000),
            ("price_ent_m", "month", 9900),
            ("price_ent_y", "year", 99000),
            ("price_other", "month", 1500),
        ],
    )
    def test_matches_stripe_prices_by_amount_and_interval(self, _prices):
        call_command("seed_demo", stdout=StringIO())

        pro = Plan.objects.get(code="PRO")
        enterprise = Plan.objects.get(code="ENTERPRISE")
        self.assertEqual(pro.stripe_monthly_price_id, "price_pro_m")
        self.assertEqual(pro.stripe_annual_price_id, "price_pro_y")
        self.assertEqual(enterprise.stripe_monthly_price_id, "price_ent_m")
        self.assertEqual(enterprise.stripe_annual_price_id, "price_ent_y")
        self.assertIsNone(Plan.objects.get(code="FREE").stripe_monthly_price_id)

    @patch(
        "apps.core.management.commands.seed_demo.Command.stripe_prices",
        return_value=[
            ("price_a", "month", 2900),
            ("price_b", "month", 2900),
        ],
    )
    def test_ambiguous_match_is_left_empty(self, _prices):
        call_command("seed_demo", stdout=StringIO())

        self.assertIsNone(Plan.objects.get(code="PRO").stripe_monthly_price_id)

    @patch(
        "apps.core.management.commands.seed_demo.Command.stripe_prices",
        return_value=[("price_pro_m", "month", 2900)],
    )
    def test_existing_plans_without_prices_are_filled(self, _prices):
        Plan.objects.create(
            code="PRO", name="Pro", monthly_price=Decimal("29.00"),
            annual_price=Decimal("290.00"),
        )

        call_command("seed_demo", stdout=StringIO())

        self.assertEqual(
            Plan.objects.get(code="PRO").stripe_monthly_price_id,
            "price_pro_m",
        )

    @patch(
        "apps.core.management.commands.seed_demo.Command.stripe_prices",
        return_value=[("price_from_stripe", "month", 2900)],
    )
    @patch.dict("os.environ", {"DEMO_STRIPE_PRO_MONTHLY_PRICE": "price_env"})
    def test_env_price_wins(self, _prices):
        call_command("seed_demo", stdout=StringIO())

        self.assertEqual(
            Plan.objects.get(code="PRO").stripe_monthly_price_id,
            "price_env",
        )
