import json as json_mod

from django.apps import apps
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from cu.commerce.harvester.models import DealerProduct


@csrf_exempt
def products_variant_add_api(request, pk):
    """Create a new child variant under parent product pk."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    Product = apps.get_model("catalogue", "Product")

    try:
        parent = Product.objects.get(pk=pk)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Parent not found"}, status=404)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        data = {}

    title = data.get("title", f"{parent.title} — variant")
    upc = data.get("upc", "")

    child = Product.objects.create(
        parent=parent,
        structure="child",
        title=title,
        upc=upc or None,
        product_class=parent.product_class,
        is_public=parent.is_public,
    )

    if parent.structure == "standalone":
        parent.structure = "parent"
        parent.save(update_fields=["structure"])

    dp_id = data.get("dealer_product_id")
    if dp_id:
        try:
            dp = DealerProduct.objects.get(pk=dp_id)
            dp.canonical_product = child
            dp.save(update_fields=["canonical_product"])

            StockRecord = apps.get_model("partner", "StockRecord")
            Partner = apps.get_model("partner", "Partner")
            sr = StockRecord.objects.filter(product=child).first()
            if sr is None:
                partner = Partner.objects.first()
                if not partner:
                    partner = Partner.objects.create(name="Default")
                sr = StockRecord(
                    product=child,
                    partner=partner,
                    partner_sku=child.upc or f"PIM-{child.id}",
                )
            sr.num_in_stock = dp.quantity or 0
            if dp.price_retail_uah:
                sr.price = float(dp.price_retail_uah)
            sr.save()

            if dp.price_sale_uah:
                child.sale_price = dp.price_sale_uah
                child.save(update_fields=["sale_price"])
        except DealerProduct.DoesNotExist:
            pass

    return JsonResponse({"ok": True, "id": child.id, "title": child.title})


@csrf_exempt
def products_variant_delete_api(request, pk):
    """Delete a child variant product."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    Product = apps.get_model("catalogue", "Product")

    try:
        product = Product.objects.get(pk=pk)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    if product.structure != "child":
        return JsonResponse({"error": "Only child variants can be deleted"}, status=400)

    parent = product.parent
    product.delete()

    if parent and not parent.children.exists():
        parent.structure = "standalone"
        parent.save(update_fields=["structure"])

    return JsonResponse({"ok": True})
