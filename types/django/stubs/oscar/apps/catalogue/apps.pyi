"""Oscar catalogue app config."""

from oscar.core.application import OscarConfig

class CatalogueConfig(OscarConfig):
    name: str
    verbose_name: str

    def ready(self) -> None: ...
