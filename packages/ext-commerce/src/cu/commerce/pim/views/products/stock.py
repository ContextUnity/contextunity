import json as json_mod

from django.apps import apps
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from cu.commerce.harvester.models import DealerProduct


def products_stock_search_api(request):
    """Search DealerProducts for quick linking."""
    q = request.GET.get("q", "").strip()
    limit = min(int(request.GET.get("limit", 20)), 50)

    if not q or len(q) < 2:
        return JsonResponse({"results": []})

    qs = (
        DealerProduct.objects.select_related("dealer")
        .filter(Q(name__icontains=q) | Q(sku__icontains=q) | Q(ean__icontains=q))
        .order_by("-updated_at")[:limit]
    )

    results = [
        {
            "id": dp.id,
            "name": dp.name,
            "sku": dp.sku or "",
            "dealer": dp.dealer.code if dp.dealer else "",
            "quantity": dp.quantity or 0,
            "price": float(dp.price_retail_uah) if dp.price_retail_uah else None,
            "canonical_pk": dp.canonical_product_id,
        }
        for dp in qs
    ]

    return JsonResponse({"results": results})


@csrf_exempt
def products_stock_link_api(request, pk):
    """Link or unlink a DealerProduct to an Oscar Product."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    Product = apps.get_model("catalogue", "Product")

    try:
        product = Product.objects.get(pk=pk)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    dp_id = data.get("dealer_product_id")
    action = data.get("action", "link")

    if not dp_id:
        return JsonResponse({"error": "dealer_product_id required"}, status=400)

    try:
        dp = DealerProduct.objects.get(pk=dp_id)
    except DealerProduct.DoesNotExist:
        return JsonResponse({"error": "DealerProduct not found"}, status=404)

    if action == "link":
        dp.canonical_product = product
        dp.save(update_fields=["canonical_product"])

        product_fields_to_update = []
        if not product.upc and dp.sku:
            product.upc = dp.sku
            product_fields_to_update.append("upc")
        if dp.name and (not product.title or product.title.endswith("— variant")):
            product.title = dp.name
            product_fields_to_update.append("title")
        if product_fields_to_update:
            product.save(update_fields=product_fields_to_update)

        extra = getattr(product, "extra_attrs", {}) or {}
        if not isinstance(extra, dict):
            extra = {}
        if not extra.get("stock_locked", False):
            StockRecord = apps.get_model("partner", "StockRecord")
            Partner = apps.get_model("partner", "Partner")
            sr = StockRecord.objects.filter(product=product).first()
            if sr is None:
                partner = Partner.objects.first()
                if not partner:
                    partner = Partner.objects.create(name="Default")
                sr = StockRecord(
                    product=product,
                    partner=partner,
                    partner_sku=product.upc or f"PIM-{product.id}",
                )
            total_qty = 0
            best_price = None
            best_sale_price = None
            for linked_dp in DealerProduct.objects.filter(canonical_product=product):
                total_qty += linked_dp.quantity or 0
                if linked_dp.price_retail_uah and best_price is None:
                    best_price = float(linked_dp.price_retail_uah)
                if linked_dp.price_sale_uah and best_sale_price is None:
                    best_sale_price = float(linked_dp.price_sale_uah)

            sr.num_in_stock = total_qty
            if best_price is not None:
                sr.price = best_price
            sr.save()

            if best_sale_price is not None:
                product.sale_price = best_sale_price
                product.save(update_fields=["sale_price"])

    elif action == "unlink":
        dp.canonical_product = None
        dp.save(update_fields=["canonical_product"])

        extra = getattr(product, "extra_attrs", {}) or {}
        if not isinstance(extra, dict):
            extra = {}
        if not extra.get("stock_locked", False):
            StockRecord = apps.get_model("partner", "StockRecord")
            sr = StockRecord.objects.filter(product=product).first()
            if sr:
                remaining_dps = DealerProduct.objects.filter(canonical_product=product)
                total_qty = 0
                best_price = None
                for rdp in remaining_dps:
                    total_qty += rdp.quantity or 0
                    if rdp.price_retail_uah and best_price is None:
                        best_price = float(rdp.price_retail_uah)

                sr.num_in_stock = total_qty
                if best_price is not None:
                    sr.price = best_price
                elif not remaining_dps.exists():
                    sr.price = None
                sr.save()
    else:
        return JsonResponse({"error": "action must be 'link' or 'unlink'"}, status=400)

    return JsonResponse({"ok": True})


@csrf_exempt
def products_stock_save_api(request, pk):
    """Save manual price, sale_price, stock for a product or variant."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    Product = apps.get_model("catalogue", "Product")
    StockRecord = apps.get_model("partner", "StockRecord")
    Partner = apps.get_model("partner", "Partner")

    try:
        product = Product.objects.get(pk=pk)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    sr = StockRecord.objects.filter(product=product).first()
    if sr is None:
        partner = Partner.objects.first()
        if not partner:
            partner = Partner.objects.create(name="Default")
        sr = StockRecord(
            product=product,
            partner=partner,
            partner_sku=product.upc or f"PIM-{product.id}",
        )

    if "price" in data:
        val = data["price"]
        sr.price = float(val) if val not in (None, "", "—") else None

    if "stock" in data:
        val = data["stock"]
        sr.num_in_stock = int(val) if val not in (None, "", "—") else 0

    sr.save()

    sale_price_key = "sale_price" if "sale_price" in data else ("old_price" if "old_price" in data else None)
    if sale_price_key:
        val = data[sale_price_key]
        if val in (None, "", "—"):
            product.sale_price = None
        else:
            product.sale_price = float(val)
        product.save(update_fields=["sale_price"])

        extra = getattr(product, "extra_attrs", {}) or {}
        if isinstance(extra, dict) and "old_price" in extra:
            extra.pop("old_price", None)
            product.extra_attrs = extra
            product.save(update_fields=["extra_attrs"])

    if "stock_locked" in data:
        extra = getattr(product, "extra_attrs", {}) or {}
        if not isinstance(extra, dict):
            extra = {}
        extra["stock_locked"] = bool(data["stock_locked"])
        product.extra_attrs = extra
        product.save(update_fields=["extra_attrs"])

    return JsonResponse({"ok": True})
