import oscar.apps.catalogue.apps as apps


class CatalogueConfig(apps.CatalogueConfig):
    name = "src.catalogue"
    verbose_name = "Catalogue"

    def ready(self):
        super().ready()
        # NOTE: Brain sync signals removed (2026-02-05)
        # Per-save Temporal workflows are inefficient for bulk operations.
        # Use batch sync instead: mise run sync-to-brain

