from django import forms
from django.contrib import admin
from django_ckeditor_5.widgets import CKEditor5Widget
from oscar.core.loading import get_model

from .mixins import JazzminTranslatableAdmin

Category = get_model("catalogue", "Category")


class CategoryForm(forms.ModelForm):
    """Form with CKEditor for description."""

    description = forms.CharField(widget=CKEditor5Widget(), required=False)
    meta_description = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)

    class Meta:
        model = Category
        fields = "__all__"


@admin.register(Category)
class CategoryAdmin(JazzminTranslatableAdmin):
    """Category admin with Unfold UI and translation toggle for name/description/slug."""

    form = CategoryForm
    list_display = ["name", "slug", "is_ready_for_site", "depth"]
    list_filter = ["is_ready_for_site", "depth"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ("name",)}

    translatable_fields = ["name", "description", "slug"]
    exclude = ["translations"]

    fieldsets = (
        (
            None,
            {
                "fields": ("name", "slug", "description", "is_ready_for_site"),
            },
        ),
        (
            "SEO",
            {
                "fields": ("meta_title", "meta_description"),
                "classes": ("collapse",),
            },
        ),
        (
            "External",
            {
                "fields": ("external_id",),
                "classes": ("collapse",),
            },
        ),
    )
