"""
Editor UI Views — Category PIM endpoints.
"""

import json as json_mod

from django.apps import apps
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.db.models import Q, Count


def categories_view(request):
    """Renders the Categories PIM page with AG Grid."""
    Category = apps.get_model("catalogue", "Category")
    stats = {
        "total": Category.objects.count(),
        "root": Category.get_root_nodes().count(),
    }
    return render(
        request,
        "pim/categories/categories.html",
        {"stats": stats, "pim_active": "categories"},
    )


def categories_api(request):
    """
    JSON API for the Categories PIM grid.
    Returns categories with hierarchy info, product counts, and full bilingual data.
    """
    Category = apps.get_model("catalogue", "Category")

    search = request.GET.get("search", "")
    parent_id = request.GET.get("parentId")

    if parent_id:
        qs = Category.objects.filter(
            path__startswith=Category.objects.get(pk=parent_id).path,
            depth=Category.objects.get(pk=parent_id).depth + 1,
        )
    else:
        qs = Category.objects.all()

    if search:
        qs = qs.filter(
            Q(name__icontains=search)
            | Q(slug__icontains=search)
            | Q(external_id__icontains=search)
        )

    # Annotate with product count
    qs = qs.annotate(product_count=Count("product"))
    qs = qs.order_by("path")

    # Pre-fetch children for all categories (not just filtered qs)
    all_cats = list(qs)
    all_category_children = Category.objects.annotate(
        product_count=Count("product")
    ).order_by("path")
    children_map = {}
    for c in all_category_children:
        if c.depth > 1:
            try:
                p = c.get_parent()
                if p:
                    children_map.setdefault(p.id, []).append(c)
            except Exception:
                pass

    rows = []
    for cat in all_cats:
        # Get image URL (local or external channel)
        image_url = ""
        if cat.image:
            try:
                image_url = cat.image.url
            except Exception:
                pass
        if not image_url:
            image_url = getattr(cat, "image_url", "") or ""

        # Get parent info
        parent = cat.get_parent()
        parent_name = parent.name if parent else ""
        parent_id_val = parent.id if parent else None

        # Get children info
        kids = children_map.get(cat.id, [])
        children_list = [
            {
                "id": k.id,
                "name": k.name,
                "product_count": getattr(k, "product_count", 0),
            }
            for k in kids
        ]

        rows.append(
            {
                "id": cat.id,
                "name": cat.name,
                "slug": cat.slug,
                "full_name": cat.full_name,
                "description": cat.description or "",
                "long_description": cat.long_description or "",
                "meta_title": cat.meta_title or "",
                "meta_description": cat.meta_description or "",
                "image": image_url,
                "image_url": getattr(cat, "image_url", "") or "",
                "depth": cat.depth,
                "numchild": cat.numchild,
                "product_count": cat.product_count,
                "is_public": cat.is_public,
                "is_ready_for_site": getattr(cat, "is_ready_for_site", False),
                "external_id": getattr(cat, "external_id", ""),
                "parent_name": parent_name,
                "parent_id": parent_id_val,
                "translations": getattr(cat, "translations", {}) or {},
                "slug_history": getattr(cat, "slug_history", []) or [],
                "children": children_list,
            }
        )

    return JsonResponse({"rows": rows, "totalCount": len(rows)})


def categories_tree_api(request):
    """Return a flat list of categories for parent selection dropdown.

    Returns: [{id, name, full_name, depth}]
    """
    Category = apps.get_model("catalogue", "Category")
    cats = Category.objects.order_by("path").values("id", "name", "depth")

    items = []
    for cat in cats:
        indent = "—" * (cat["depth"] - 1)
        display = f"{indent} {cat['name']}" if indent else cat["name"]
        items.append(
            {
                "id": cat["id"],
                "name": cat["name"],
                "display": display.strip(),
                "depth": cat["depth"],
            }
        )

    return JsonResponse({"items": items})


@csrf_exempt
@require_http_methods(["POST"])
def category_save_api(request, pk):
    """Save edits to a Category from the PIM categories page.

    Handles:
    - Name/slug changes with slug history
    - Bilingual translations (name, description, meta_title, meta_description, slug)
    - Parent change (reparenting via treebeard)
    - Meta SEO fields
    - Description (supports HTML/CKEditor content)
    """
    Category = apps.get_model("catalogue", "Category")
    try:
        category = Category.objects.get(pk=pk)
    except Category.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    # Track if slug changed for SEO history
    if "slug" in data and data["slug"] and data["slug"] != category.slug:
        category.change_slug(data["slug"])

    if "name" in data:
        category.name = data["name"]
    if "description" in data:
        category.description = data["description"]
    if "long_description" in data:
        category.long_description = data["long_description"]
    if "is_public" in data:
        category.is_public = data["is_public"]
    if "is_ready_for_site" in data:
        category.is_ready_for_site = data["is_ready_for_site"]
    if "meta_title" in data:
        category.meta_title = data["meta_title"]
    if "meta_description" in data:
        category.meta_description = data["meta_description"]

    # Translations — full bilingual support
    if "translations" in data:
        category.translations = data["translations"]

    category.save()

    # Handle parent change (treebeard move)
    if "parent_id" in data:
        new_parent_id = data["parent_id"]
        current_parent = category.get_parent()
        current_parent_id = current_parent.id if current_parent else None

        if new_parent_id != current_parent_id:
            try:
                if new_parent_id:
                    new_parent = Category.objects.get(pk=new_parent_id)
                    category.move_to_parent(new_parent)
                else:
                    category.move_to_parent(None)
                # Refresh from DB after treebeard move
                category.refresh_from_db()
            except Category.DoesNotExist:
                return JsonResponse({"error": "Parent not found"}, status=404)
            except Exception as e:
                return JsonResponse({"error": f"Move failed: {e}"}, status=400)

    return JsonResponse({"ok": True, "id": category.id})


@csrf_exempt
@require_http_methods(["POST"])
def category_create_api(request):
    """Create a new Category.

    POST body: {name, slug?, parent_id?, translations?, is_public?}
    """
    from src.core.translations import make_slug, transliterate_uk

    Category = apps.get_model("catalogue", "Category")

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    name = data.get("name", "").strip()
    if not name:
        return JsonResponse({"error": "Name is required"}, status=400)

    slug = data.get("slug", "").strip()
    if not slug:
        slug = make_slug(transliterate_uk(name))

    parent_id = data.get("parent_id")
    translations = data.get("translations", {})
    is_public = data.get("is_public", True)
    description = data.get("description", "")

    try:
        kwargs = {
            "name": name,
            "slug": slug,
            "translations": translations,
            "is_public": is_public,
            "description": description,
        }

        if parent_id:
            parent = Category.objects.get(pk=parent_id)
            category = parent.add_child(**kwargs)
        else:
            category = Category.add_root(**kwargs)

        return JsonResponse(
            {
                "ok": True,
                "id": category.id,
                "name": category.name,
                "slug": category.slug,
            }
        )
    except Category.DoesNotExist:
        return JsonResponse({"error": "Parent not found"}, status=404)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)


@csrf_exempt
@require_http_methods(["POST"])
def category_move_api(request, pk):
    """Move a category to a new position in the tree (drag-and-drop).

    POST body: {target_id, position}
    position: "inside" (child of target), "before", "after"
    """
    Category = apps.get_model("catalogue", "Category")

    try:
        category = Category.objects.get(pk=pk)
    except Category.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    target_id = data.get("target_id")
    position = data.get("position", "inside")  # inside, before, after

    if not target_id:
        return JsonResponse({"error": "target_id required"}, status=400)

    try:
        target = Category.objects.get(pk=target_id)
    except Category.DoesNotExist:
        return JsonResponse({"error": "Target not found"}, status=404)

    # Map position to treebeard's pos argument
    pos_map = {
        "inside": "last-child",
        "before": "left",
        "after": "right",
    }
    pos = pos_map.get(position, "last-child")

    try:
        # Save old path for slug history
        from django.utils import timezone

        history = category.slug_history or []
        history.append(
            {
                "slug": category.slug,
                "full_name": category.full_name,
                "moved_at": timezone.now().isoformat(),
                "type": "tree_move",
            }
        )
        category.slug_history = history
        category.save(update_fields=["slug_history"])

        # Perform the treebeard move
        category.move(target, pos=pos)
        category.refresh_from_db()

        return JsonResponse(
            {
                "ok": True,
                "id": category.id,
                "full_name": category.full_name,
                "depth": category.depth,
            }
        )
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)


@csrf_exempt
@require_http_methods(["POST"])
def category_image_upload_api(request, pk):
    """Upload or replace the image for a category."""
    Category = apps.get_model("catalogue", "Category")
    try:
        category = Category.objects.get(pk=pk)
    except Category.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    f = request.FILES.get("image")
    if not f:
        return JsonResponse({"error": "No file provided"}, status=400)

    # Replace existing image
    if category.image:
        try:
            category.image.delete(save=False)
        except Exception:
            pass

    category.image = f
    category.save(update_fields=["image"])

    try:
        url = category.image.url
    except Exception:
        url = ""

    return JsonResponse({"ok": True, "image": url})


@csrf_exempt
@require_http_methods(["POST"])
def category_image_delete_api(request, pk):
    """Delete the image for a category."""
    Category = apps.get_model("catalogue", "Category")
    try:
        category = Category.objects.get(pk=pk)
    except Category.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    if category.image:
        try:
            category.image.delete(save=False)
        except Exception:
            pass
        category.image = ""
        category.save(update_fields=["image"])

    return JsonResponse({"ok": True})
