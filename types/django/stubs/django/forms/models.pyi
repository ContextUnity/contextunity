from typing import Generic, TypeVar

from django.db import models
from django.forms import Field, Form

_ModelT = TypeVar("_ModelT", bound=models.Model, default=models.Model)
_ChoiceModelT = TypeVar("_ChoiceModelT", bound=models.Model, default=models.Model, covariant=True)

class ModelForm(Form, Generic[_ModelT]):
    instance: _ModelT | None
    base_fields: dict[str, Field]

    def __init__(self, *args: object, **kwargs: object) -> None: ...
    def save(self, commit: bool = True) -> _ModelT: ...
    def save_m2m(self) -> None: ...

class ModelChoiceField(Field, Generic[_ChoiceModelT]):
    choices: object
    label: str
    required: bool

    def __init__(self, queryset: object, **kwargs: object) -> None: ...

class BaseInlineFormSet:
    def __init__(self, *args: object, **kwargs: object) -> None: ...
