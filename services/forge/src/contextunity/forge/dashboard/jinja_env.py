"""Shared Jinja2 environment for Forge dashboard templates."""

from __future__ import annotations

from collections.abc import MutableMapping
from pathlib import Path
from typing import cast

from jinja2 import Environment, FileSystemLoader, pass_context, select_autoescape
from jinja2.runtime import Context
from starlette.templating import Jinja2Templates

from contextunity.forge.auth.web_security import csp_nonce, ensure_csrf_token
from contextunity.forge.dashboard.filters import (
    floatformat,
    format_fixed,
    format_ms,
    human_date,
    json_script,
    pprint_json,
    truncate_id,
    truncatechars,
)

_TEMPLATES_DIR = Path(__file__).parent / "templates"


@pass_context
def _template_csp_nonce(context: Context) -> str:
    return csp_nonce(context["request"])


@pass_context
def _template_csrf_token(context: Context) -> str:
    return ensure_csrf_token(context["request"])


def _install_dashboard_filters(env: Environment) -> None:
    template_globals = cast("MutableMapping[str, object]", env.globals)
    template_globals["csp_nonce"] = _template_csp_nonce
    template_globals["csrf_token"] = _template_csrf_token
    env.filters["human_date"] = human_date
    env.filters["format_ms"] = format_ms
    env.filters["truncate_id"] = truncate_id
    env.filters["floatformat"] = floatformat
    env.filters["format_fixed"] = format_fixed
    env.filters["truncatechars"] = truncatechars
    env.filters["pprint_json"] = pprint_json
    env.filters["json_script"] = json_script


def make_jinja_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    _install_dashboard_filters(env)
    return env


def dashboard_templates() -> Jinja2Templates:
    templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))
    _install_dashboard_filters(templates.env)
    return templates


__all__ = ["make_jinja_env", "dashboard_templates", "TEMPLATES_DIR"]

TEMPLATES_DIR = _TEMPLATES_DIR
