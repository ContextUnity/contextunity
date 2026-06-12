"""Shared Jinja2 environment for Forge dashboard templates."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.templating import Jinja2Templates

from contextunity.forge.dashboard.filters import FILTERS

_TEMPLATES_DIR = Path(__file__).parent / "templates"


def make_jinja_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters.update(FILTERS)
    return env


def dashboard_templates() -> Jinja2Templates:
    templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))
    templates.env.filters.update(FILTERS)
    return templates


__all__ = ["make_jinja_env", "dashboard_templates", "TEMPLATES_DIR"]

TEMPLATES_DIR = _TEMPLATES_DIR
