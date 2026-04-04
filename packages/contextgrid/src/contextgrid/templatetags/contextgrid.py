import json

from django import template

from contextgrid.models import GridPreference

register = template.Library()


def get_grid_state(context, grid_id):
    request = context.get("request")
    if not request or not request.user.is_authenticated:
        return "null", "[]"
    try:
        pref = GridPreference.objects.get(user=request.user, grid_id=grid_id)
        return json.dumps(pref.col_presets), json.dumps(pref.searches)
    except GridPreference.DoesNotExist:
        return "null", "[]"


@register.inclusion_tag("contextgrid/toolbar_and_modal.html", takes_context=True)
def render_contextgrid_toolbar(context, grid_id):
    presets, searches = get_grid_state(context, grid_id)
    return {"grid_id": grid_id, "ag_grid_presets": presets, "ag_grid_searches": searches}


@register.inclusion_tag("contextgrid/search_bar.html")
def render_contextgrid_search(grid_id):
    return {"grid_id": grid_id}


@register.inclusion_tag("contextgrid/gear_button.html")
def render_contextgrid_gear(grid_id):
    return {"grid_id": grid_id}


@register.inclusion_tag("contextgrid/modal.html")
def render_contextgrid_modal(grid_id):
    return {"grid_id": grid_id}


@register.inclusion_tag("contextgrid/scripts.html", takes_context=True)
def contextgrid_scripts(context, grid_id, options_var="gridOptions", container_id="myGrid", groups_order=None):
    presets, searches = get_grid_state(context, grid_id)
    return {
        "grid_id": grid_id,
        "options_var": options_var,
        "container_id": container_id,
        "groups_order": json.dumps(
            [g.strip() for g in groups_order.split(",")] if isinstance(groups_order, str) else groups_order
        )
        if groups_order
        else "null",
        "ag_grid_presets": presets,
        "ag_grid_searches": searches,
    }
