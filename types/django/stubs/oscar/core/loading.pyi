"""Oscar dynamic model/class loader."""

from typing import Literal, overload

from django.db.models import Model
from oscar.apps.catalogue.models import (
    AttributeOption,
    AttributeOptionGroup,
    Category,
    Product,
    ProductAttribute,
    ProductAttributeValue,
    ProductClass,
    ProductImage,
)
from oscar.apps.partner.models import Partner, StockRecord

@overload
def get_model(app_label: Literal["catalogue"], model_name: Literal["Product"]) -> type[Product]: ...
@overload
def get_model(app_label: Literal["catalogue"], model_name: Literal["Category"]) -> type[Category]: ...
@overload
def get_model(app_label: Literal["catalogue"], model_name: Literal["ProductClass"]) -> type[ProductClass]: ...
@overload
def get_model(app_label: Literal["catalogue"], model_name: Literal["ProductAttribute"]) -> type[ProductAttribute]: ...
@overload
def get_model(
    app_label: Literal["catalogue"], model_name: Literal["ProductAttributeValue"]
) -> type[ProductAttributeValue]: ...
@overload
def get_model(
    app_label: Literal["catalogue"], model_name: Literal["AttributeOptionGroup"]
) -> type[AttributeOptionGroup]: ...
@overload
def get_model(app_label: Literal["catalogue"], model_name: Literal["AttributeOption"]) -> type[AttributeOption]: ...
@overload
def get_model(app_label: Literal["catalogue"], model_name: Literal["ProductImage"]) -> type[ProductImage]: ...
@overload
def get_model(app_label: Literal["partner"], model_name: Literal["StockRecord"]) -> type[StockRecord]: ...
@overload
def get_model(app_label: Literal["partner"], model_name: Literal["Partner"]) -> type[Partner]: ...
@overload
def get_model(app_label: str, model_name: str) -> type[Model]: ...
@overload
def get_model(app_label: str, model_name: str, *, require_ready: bool = True) -> type[Model]: ...
def get_model(app_label: str, model_name: str, **kwargs: object) -> type[Model]: ...
def get_class(module_label: str, classname: str) -> type[object]: ...
