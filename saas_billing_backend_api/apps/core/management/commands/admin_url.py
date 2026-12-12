"""Print the path the Django admin is served at (see ADMIN_URL)."""

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Print the Django admin path (it is not /admin/ in production)."

    def handle(self, *args, **options):
        self.stdout.write(f"/{settings.ADMIN_URL}")
