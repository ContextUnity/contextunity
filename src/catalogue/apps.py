import oscar.apps.catalogue.apps as apps


class CatalogueConfig(apps.CatalogueConfig):
    name = "src.catalogue"
    verbose_name = "Catalogue"

    def ready(self):
        super().ready()
        import src.catalogue.signals  # noqa
