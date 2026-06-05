from typing import Generic, TypeVar

from django.forms.widgets import Textarea as Textarea
from django.forms.widgets import TextInput as TextInput
from django.forms.widgets import Widget as Widget

_ModelT = TypeVar("_ModelT", contravariant=False)

class Field:
    initial: object
    required: bool
    label: str
    help_text: str

    def __init__(self, *args: object, **kwargs: object) -> None: ...

class CharField(Field):
    def __init__(self, *args: object, **kwargs: object) -> None: ...

class Form:
    fields: dict[str, Field]
    cleaned_data: dict[str, object]

    def __init__(self, *args: object, **kwargs: object) -> None: ...

class ModelForm(Form, Generic[_ModelT]):
    instance: _ModelT | None

    def __init__(self, *args: object, **kwargs: object) -> None: ...
    def save(self, commit: bool = True) -> _ModelT: ...
    def save_m2m(self) -> None: ...

__all__ = ["CharField", "Field", "Form", "ModelForm", "TextInput", "Textarea", "Widget"]
