import json as json_mod

from django.apps import apps
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt


@csrf_exempt
def products_save_api(request, pk):
    """
    Save edits to an Oscar Product from the PIM catalog modal.
    Accepts JSON body with fields to update.
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    Product = apps.get_model("catalogue", "Product")
    product = get_object_or_404(Product, pk=pk)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    if "title" in data:
        product.title = data["title"]
    if "upc" in data:
        product.upc = data["upc"] or None
    if "description" in data:
        product.description = data["description"]
    if "is_public" in data:
        product.is_public = data["is_public"]

    if "product_class_id" in data:
        ProductClass = apps.get_model("catalogue", "ProductClass")
        if data["product_class_id"]:
            try:
                product.product_class = ProductClass.objects.get(pk=data["product_class_id"])
            except ProductClass.DoesNotExist:
                pass
        else:
            product.product_class = None

    if "brand_id" in data:
        WikiBrand = apps.get_model("src_wiki", "Brand")
        if data["brand_id"]:
            try:
                product.brand = WikiBrand.objects.get(pk=data["brand_id"])
            except WikiBrand.DoesNotExist:
                pass
        else:
            product.brand = None

    if "category_ids" in data:
        Category = apps.get_model("catalogue", "Category")
        cats = Category.objects.filter(id__in=data["category_ids"])
        product.categories.set(cats)

    from cu.commerce.core.translations import get_primary_language

    primary_lang = get_primary_language()

    translations = product.translations or {}
    if not isinstance(translations, dict):
        translations = {}

    def _set_t(field, lang, value):
        if field not in translations or not isinstance(translations[field], dict):
            translations[field] = {}
        translations[field][lang] = value

    if "title" in data:
        _set_t("title", primary_lang, data["title"])
    if "title_en" in data:
        _set_t("title", "en", data["title_en"])
    if "description" in data:
        _set_t("description", primary_lang, data["description"])
    if "description_en" in data:
        _set_t("description", "en", data["description_en"])

    if "seo" in data:
        extra = product.extra_attrs or {}
        if not isinstance(extra, dict):
            extra = {}
        seo_data = data["seo"]
        for key in ("meta_title", "meta_description", "meta_keywords"):
            if key not in extra or not isinstance(extra.get(key), dict):
                extra[key] = {}
            extra[key][primary_lang] = seo_data.get(key, "")
        product.extra_attrs = extra
        product.meta_title = (seo_data.get("meta_title", "") or "")[:255]
        product.meta_description = seo_data.get("meta_description", "") or ""
        if seo_data.get("slug"):
            product.slug = seo_data["slug"]
            _set_t("slug", primary_lang, seo_data["slug"])

    if "seo_en" in data:
        extra = product.extra_attrs or {}
        if not isinstance(extra, dict):
            extra = {}
        seo_en = data["seo_en"]
        for key in ("meta_title", "meta_description"):
            if key in seo_en:
                if key not in extra or not isinstance(extra.get(key), dict):
                    extra[key] = {}
                extra[key]["en"] = seo_en[key]
        product.extra_attrs = extra
        if seo_en.get("slug"):
            _set_t("slug", "en", seo_en["slug"])

    product.translations = translations

    if "attr_updates" in data:
        ProductAttributeValue = apps.get_model("catalogue", "ProductAttributeValue")
        for attr_update in data["attr_updates"]:
            action = attr_update.get("action")
            if action == "update" and "id" in attr_update:
                try:
                    av = ProductAttributeValue.objects.get(pk=attr_update["id"])
                    av.value_text = attr_update.get("value", "")
                    av.save()
                except ProductAttributeValue.DoesNotExist:
                    pass
            elif action == "delete" and "id" in attr_update:
                ProductAttributeValue.objects.filter(pk=attr_update["id"]).delete()
            elif action == "add":
                ProductAttribute = apps.get_model("catalogue", "ProductAttribute")
                try:
                    attr = ProductAttribute.objects.get(pk=attr_update["attribute_id"])
                    ProductAttributeValue.objects.create(
                        product=product,
                        attribute=attr,
                        value_text=attr_update.get("value", ""),
                    )
                except ProductAttribute.DoesNotExist:
                    pass

    product.save()

    return JsonResponse({"ok": True, "id": product.id})


@csrf_exempt
def products_create_api(request):
    """
    Create a new Oscar Product (Standalone).
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    Product = apps.get_model("catalogue", "Product")
    ProductClass = apps.get_model("catalogue", "ProductClass")
    WikiBrand = apps.get_model("src_wiki", "Brand")
    Category = apps.get_model("catalogue", "Category")
    DealerProduct = apps.get_model("harvester", "DealerProduct")

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    title = data.get("title")
    if not title:
        return JsonResponse({"error": "Title is required"}, status=400)

    try:
        product_class = ProductClass.objects.first()
        if data.get("product_class_id"):
            product_class = ProductClass.objects.get(pk=data["product_class_id"])
    except ProductClass.DoesNotExist:
        return JsonResponse({"error": "ProductClass not found"}, status=400)

    brand = None
    if data.get("brand_id"):
        try:
            brand = WikiBrand.objects.get(pk=data["brand_id"])
        except WikiBrand.DoesNotExist:
            pass

    category = None
    if data.get("category_id"):
        try:
            category = Category.objects.get(pk=data["category_id"])
        except Category.DoesNotExist:
            pass

    product = Product.objects.create(
        structure="standalone",
        title=title,
        upc=data.get("upc") or None,
        product_class=product_class,
        brand=brand,
        is_public=False,
    )

    if category:
        product.categories.add(category)

    # If linked to a dealer product, perform manual assign equivalent
    dealer_product_id = data.get("dealer_product_id")
    if dealer_product_id:
        try:
            dp = DealerProduct.objects.get(id=dealer_product_id)
            dp.canonical_product_id = product.id
            dp.matching_status = "manual"
            dp.status = "matched"
            dp.matching_notes = "Manually created and assigned by operator."
            dp.matching_confidence = 1.0
            dp.save(
                update_fields=[
                    "canonical_product_id",
                    "matching_status",
                    "status",
                    "matching_notes",
                    "matching_confidence",
                ]
            )

            # Create StockRecord
            StockRecord = apps.get_model("partner", "StockRecord")
            Partner = apps.get_model("partner", "Partner")
            partner = Partner.objects.first()
            if not partner:
                partner = Partner.objects.create(name="Default")

            sr = StockRecord(
                product=product,
                partner=partner,
                partner_sku=product.upc or f"PIM-{product.id}",
                num_in_stock=dp.quantity or 0,
            )
            if dp.price_retail_uah:
                sr.price = float(dp.price_retail_uah)
            sr.save()

            if dp.price_sale_uah:
                product.sale_price = dp.price_sale_uah
                product.save(update_fields=["sale_price"])

        except DealerProduct.DoesNotExist:
            pass

    return JsonResponse({"ok": True, "id": product.id, "title": product.title})
