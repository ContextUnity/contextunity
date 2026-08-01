"""Taxonomy JSON schemas."""

from typing_extensions import TypedDict

# -- Taxonomy JSON schemas ------------------------------------------------------


class TaxonomyCategoryData(TypedDict, total=False):
    """Single category entry in taxonomy.json."""

    keywords: list[str]


class TaxonomyData(TypedDict, total=False):
    """Schema of taxonomy.json."""

    categories: dict[str, TaxonomyCategoryData]
    canonical_map: dict[str, str]


class TokenInfoDict(TypedDict, total=False):
    """Metadata dictionary for tracking token access usage in traces."""

    token_id: str
    tenant_id: str
    owner: str
    user_id: str
    agent_id: str
    user_namespace: str
    permissions: list[str]
    allowed_tenants: list[str]
