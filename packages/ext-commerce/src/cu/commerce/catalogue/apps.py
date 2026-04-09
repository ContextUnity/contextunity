import oscar.apps.catalogue.apps as apps


class CatalogueConfig(apps.CatalogueConfig):
    name = \"cu.commerce.catalogue\"
    verbose_name = "Catalogue"

    def ready(self):
        super().ready()
        # NOTE: Per-save Brain sync signals not registered here.
        # Brain sync is batch-based via Huey tasks or management commands.
