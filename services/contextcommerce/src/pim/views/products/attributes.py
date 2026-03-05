import json

from django.apps import apps
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt


def products_options_api(request):
    """
    Returns options for catalog editing dropdowns: brands, categories, product classes, attributes.
    """
    WikiBrand = apps.get_model("src_wiki", "Brand")
    Category = apps.get_model("catalogue", "Category")
    ProductClass = apps.get_model("catalogue", "ProductClass")
    ProductAttribute = apps.get_model("catalogue", "ProductAttribute")

    brands = [{"id": b.id, "name": b.name} for b in WikiBrand.objects.all().order_by("name")]
    categories = [
        {"id": c.id, "name": c.full_name if hasattr(c, "full_name") else c.name}
        for c in Category.objects.all().order_by("name")
    ]
    product_classes = [{"id": pc.id, "name": pc.name} for pc in ProductClass.objects.all().order_by("name")]
    attributes = [
        {
            "id": a.id,
            "name": a.name,
            "type": a.type,
            "product_class_id": a.product_class_id,
            "product_class_name": a.product_class.name if a.product_class else None,
        }
        for a in ProductAttribute.objects.select_related("product_class").all().order_by("product_class__name", "name")
    ]

    return JsonResponse(
        {
            "brands": brands,
            "categories": categories,
            "product_classes": product_classes,
            "attributes": attributes,
        }
    )


@csrf_exempt
def products_attribute_create_api(request):
    """Create a new ProductAttribute, optionally assigned to a product class."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    data = json.loads(request.body)
    name = data.get("name", "").strip()
    if not name:
        return JsonResponse({"error": "Name required"}, status=400)

    attr_type = data.get("type", "text")
    product_class_id = data.get("product_class_id")

    ProductAttribute = apps.get_model("catalogue", "ProductAttribute")
    ProductClass = apps.get_model("catalogue", "ProductClass")

    from django.utils.text import slugify

    code = slugify(name).replace("-", "_")
    if code and code[0].isdigit():
        code = "attr_" + code
    if not code:
        code = "attr_" + str(ProductAttribute.objects.count())

    pc = None
    if product_class_id:
        try:
            pc = ProductClass.objects.get(pk=product_class_id)
        except ProductClass.DoesNotExist:
            return JsonResponse({"error": "Product class not found"}, status=404)

    base_code = code
    counter = 1
    while ProductAttribute.objects.filter(code=code, product_class=pc).exists():
        code = f"{base_code}_{counter}"
        counter += 1

    attr = ProductAttribute.objects.create(
        name=name,
        code=code,
        type=attr_type,
        product_class=pc,
    )

    return JsonResponse(
        {
            "ok": True,
            "attribute": {
                "id": attr.id,
                "name": attr.name,
                "code": attr.code,
                "type": attr.type,
                "product_class_id": attr.product_class_id,
                "product_class_name": pc.name if pc else None,
            },
        }
    )


@csrf_exempt
def products_attribute_assign_class_api(request):
    """Assign an existing attribute to a product class."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    data = json.loads(request.body)
    attribute_id = data.get("attribute_id")
    product_class_id = data.get("product_class_id")

    if not attribute_id or not product_class_id:
        return JsonResponse({"error": "attribute_id and product_class_id required"}, status=400)

    ProductAttribute = apps.get_model("catalogue", "ProductAttribute")
    ProductClass = apps.get_model("catalogue", "ProductClass")

    try:
        attr = ProductAttribute.objects.get(pk=attribute_id)
    except ProductAttribute.DoesNotExist:
        return JsonResponse({"error": "Attribute not found"}, status=404)

    try:
        pc = ProductClass.objects.get(pk=product_class_id)
    except ProductClass.DoesNotExist:
        return JsonResponse({"error": "Product class not found"}, status=404)

    if attr.product_class_id == pc.id:
        return JsonResponse({"ok": True, "message": "Already assigned"})

    if attr.product_class is None:
        if not ProductAttribute.objects.filter(code=attr.code, product_class=pc).exists():
            attr.product_class = pc
            attr.save(update_fields=["product_class"])
            return JsonResponse({"ok": True, "attribute_id": attr.id})

    if not ProductAttribute.objects.filter(code=attr.code, product_class=pc).exists():
        new_attr = ProductAttribute.objects.create(
            name=attr.name,
            code=attr.code,
            type=attr.type,
            product_class=pc,
        )
        return JsonResponse({"ok": True, "attribute_id": new_attr.id, "created_copy": True})

    existing = ProductAttribute.objects.get(code=attr.code, product_class=pc)
    return JsonResponse({"ok": True, "attribute_id": existing.id, "already_exists": True})


@csrf_exempt
def products_sync_attributes_api(request):
    """Trigger product attribute sync from channel characteristics stored in extra_attrs."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    from django.conf import settings

    sync_path = getattr(settings, "CONTEXTCOMMERCE_SYNC_PRODUCTS_PATH", "")
    if not sync_path:
        return JsonResponse(
            {
                "ok": False,
                "error": "Sync from project not configured. Set CONTEXTCOMMERCE_SYNC_PRODUCTS_PATH to a project root path that contains connectors.sync_products.",
            },
            status=503,
        )

    import sys

    if sync_path not in sys.path:
        sys.path.insert(0, sync_path)

    try:
        from connectors.sync_products import sync_product_attributes

        limit = int(request.GET.get("limit", 0)) or None
        result = sync_product_attributes(limit=limit)
        return JsonResponse(
            {
                "ok": True,
                "created": result.created,
                "updated": result.updated,
                "skipped": result.skipped,
                "errors": result.errors[:20],
                "summary": str(result),
            }
        )
    except Exception as e:
        import traceback

        return JsonResponse(
            {
                "ok": False,
                "error": str(e),
                "traceback": traceback.format_exc(),
            },
            status=500,
        )
