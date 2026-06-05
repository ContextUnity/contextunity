from typing import Generic, TypeVar

from contextunity.commerce.core.translations_admin import TranslatableModelAdmin
from contextunity.commerce.typing import TypedModelAdmin
from django.db import models

_ModelT = TypeVar("_ModelT", bound=models.Model)

class JazzminTranslatableAdmin(TranslatableModelAdmin, TypedModelAdmin[_ModelT], Generic[_ModelT]): ...
