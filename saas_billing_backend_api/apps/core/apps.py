from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Core (health, logging, demo data)"

    def ready(self):
        # Cache invalidation on writes (apps/core/cache.py).
        from . import signals

        signals.connect()
