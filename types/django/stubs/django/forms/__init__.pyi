from django.forms.models import ModelChoiceField as ModelChoiceField
from django.forms.models import ModelForm as ModelForm
from django.forms.widgets import Textarea as Textarea
from django.forms.widgets import TextInput as TextInput
from django.forms.widgets import Widget as Widget

class Field:
    initial: object
    required: bool
    label: str
    help_text: str
    widget: Widget

    def __init__(self, *args: object, **kwargs: object) -> None: ...

class CharField(Field):
    def __init__(self, *args: object, **kwargs: object) -> None: ...

class Form:
    fields: dict[str, Field]
    cleaned_data: dict[str, object]
    changed_data: list[str]

    def __init__(self, *args: object, **kwargs: object) -> None: ...

__all__ = [
    "CharField",
    "Field",
    "Form",
    "ModelChoiceField",
    "ModelForm",
    "TextInput",
    "Textarea",
    "Widget",
]
