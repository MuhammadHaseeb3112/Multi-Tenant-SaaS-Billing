"""
Role matrix: who may call which organization endpoint.

For every role (and for a member of another organization, and for an
anonymous visitor) each endpoint must allow or refuse exactly as its
permission class says. "Allowed" means the request got past the
permission check (any status but 401/403: a POST with an empty body then
fails validation with 400).
"""

from django.urls import reverse
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.tenants.models import Membership, Organization

OWNER = Membership.Role.OWNER
ADMIN = Membership.Role.ADMIN
ACCOUNTANT = Membership.Role.ACCOUNTANT
MEMBER = Membership.Role.MEMBER
OUTSIDER = "OUTSIDER"  # member of a different organization
ANONYMOUS = "ANONYMOUS"

ALL_MEMBERS = {OWNER, ADMIN, ACCOUNTANT, MEMBER}
FINANCE = {OWNER, ADMIN, ACCOUNTANT}
ADMINS = {OWNER, ADMIN}

# (method, url name, roles allowed)
MATRIX = [
    ("get", "organization-detail", ALL_MEMBERS),
    ("get", "invoice-list-create", ALL_MEMBERS),
    ("post", "invoice-list-create", FINANCE),
    ("get", "invoice-summary", ALL_MEMBERS),
    ("get", "payment-list", FINANCE),
    ("get", "audit-log-list", ALL_MEMBERS),
    ("get", "notification-list", ALL_MEMBERS),
    ("get", "analytics-overview", ALL_MEMBERS),
    ("get", "organization-members", ADMINS),
    ("get", "organization-invitation-create", ADMINS),
    ("post", "organization-invitation-create", ADMINS),
    ("get", "api-key-list", ADMINS),
    ("post", "api-key-list", ADMINS),
]


class RoleMatrixTests(APITestCase):

    def setUp(self):
        self.org = Organization.objects.create(
            name="Org", slug="org", billing_email="b@example.com"
        )
        other = Organization.objects.create(
            name="Other", slug="other", billing_email="o@example.com"
        )

        self.users = {}
        for role in (OWNER, ADMIN, ACCOUNTANT, MEMBER, OUTSIDER):
            user = User.objects.create_user(
                email=f"{role.lower()}@example.com", password="TestPassword123"
            )
            Membership.objects.create(
                user=user,
                organization=other if role == OUTSIDER else self.org,
                role=OWNER if role == OUTSIDER else role,
            )
            self.users[role] = user

    def call(self, role, method, name):
        self.client.force_authenticate(
            None if role == ANONYMOUS else self.users[role]
        )
        url = reverse(name, kwargs={"organization_id": self.org.id})
        return getattr(self.client, method)(url, {}, format="json")

    def test_every_role_gets_exactly_its_permissions(self):
        roles = [OWNER, ADMIN, ACCOUNTANT, MEMBER, OUTSIDER, ANONYMOUS]

        for method, name, allowed in MATRIX:
            for role in roles:
                with self.subTest(endpoint=f"{method.upper()} {name}", role=role):
                    code = self.call(role, method, name).status_code

                    if role in allowed:
                        self.assertNotIn(code, (401, 403))
                    elif role == ANONYMOUS:
                        self.assertEqual(code, 401)
                    else:
                        self.assertEqual(code, 403)

    def test_platform_overview_is_staff_only(self):
        url = reverse("analytics-platform-overview")

        self.client.force_authenticate(self.users[OWNER])
        self.assertEqual(self.client.get(url).status_code, 403)

        staff = User.objects.create_user(
            email="staff@example.com", password="TestPassword123", is_staff=True
        )
        self.client.force_authenticate(staff)
        self.assertEqual(self.client.get(url).status_code, 200)
