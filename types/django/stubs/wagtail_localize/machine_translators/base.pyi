"""wagtail-localize machine translator base."""

from collections.abc import Mapping

class Locale:
    language_code: str

class StringValue:
    def render_text(self) -> str: ...

class BaseMachineTranslator:
    display_name: str
    options: Mapping[str, object]

    def __init__(self, options: Mapping[str, object]) -> None: ...
    def translate(
        self,
        source_locale: Locale,
        target_locale: Locale,
        strings: list[StringValue],
    ) -> dict[StringValue, str]: ...
    def can_translate(self, source_locale: Locale, target_locale: Locale) -> bool: ...
