from typing import NotRequired, TypedDict

class FormWidgetInnerContext(TypedDict):
    attrs: dict[str, str | int]
    name: NotRequired[str]
    value: NotRequired[str | None]
    is_hidden: NotRequired[bool]
    required: NotRequired[bool]
    template_name: NotRequired[str]

class FormWidgetContext(TypedDict):
    widget: FormWidgetInnerContext

class Widget:
    template_name: str
    attrs: dict[str, str | int]
    def __init__(self, attrs: dict[str, str | int] | None = None, **kwargs: object) -> None: ...
    def get_context(
        self,
        name: str,
        value: object | None,
        attrs: dict[str, str | int] | None,
    ) -> FormWidgetContext: ...

class Input(Widget): ...
class TextInput(Input): ...
class Textarea(Widget): ...

class Select(Widget):
    def __init__(
        self,
        attrs: dict[str, str | int] | None = None,
        choices: object = (),
        **kwargs: object,
    ) -> None: ...
