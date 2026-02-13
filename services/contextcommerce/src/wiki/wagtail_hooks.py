"""Wagtail hooks for wiki app customization."""

from django.templatetags.static import static
from django.utils.html import format_html

from wagtail import hooks


# ============================================================
# Translation Toggle Hooks (inject CSS/JS globally)
# ============================================================

@hooks.register('insert_global_admin_css')
def translation_toggle_css():
    """Inject translation toggle CSS into Wagtail admin."""
    return format_html(
        '<link rel="stylesheet" href="{}">',
        static('admin/css/inline_translation.css')
    )


@hooks.register('insert_global_admin_js')
def translation_toggle_js():
    """Inject translation toggle JS into Wagtail admin."""
    return format_html(
        '<script src="{}"></script>',
        static('admin/js/wagtail_translation_toggle.js')
    )


# ============================================================
# Wiki Menu Group - removed, using Wagtail Pages now
# ============================================================
# Brand, Technology, TechnologyCategory snippets removed.
# Content is now managed via BrandPage, TechnologyPage, etc.
# These pages appear in Pages → Wiki section in Wagtail admin.
