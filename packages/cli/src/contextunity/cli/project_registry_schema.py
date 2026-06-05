"""Backward-compatible re-exports — prefer ``contextunity.cli.introspection_client``."""

from __future__ import annotations

from contextunity.cli.introspection_client import (
    GraphEdgeRegistration,
    GraphNodeRegistration,
    GraphRegistration,
    IntrospectionProjectWire,
    PolicyRegistration,
    ProjectRegistration,
    ServiceRegistration,
    ToolRegistration,
    extract_introspection_projects,
    extract_project_registrations,
    fetch_introspection_registrations,
    normalize_project_registration,
    parse_introspection_project,
)

__all__ = [
    "GraphEdgeRegistration",
    "GraphNodeRegistration",
    "GraphRegistration",
    "IntrospectionProjectWire",
    "PolicyRegistration",
    "ProjectRegistration",
    "ServiceRegistration",
    "ToolRegistration",
    "extract_introspection_projects",
    "extract_project_registrations",
    "fetch_introspection_registrations",
    "normalize_project_registration",
    "parse_introspection_project",
]
