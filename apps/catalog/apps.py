from django.apps import AppConfig
from django.db.models.signals import post_migrate


def seed_on_migrate(sender, **kwargs):
    from .seed import seed_catalog
    seed_catalog()


class CatalogConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.catalog'
    verbose_name = 'محصولات'

    def ready(self):
        post_migrate.connect(seed_on_migrate, sender=self)
