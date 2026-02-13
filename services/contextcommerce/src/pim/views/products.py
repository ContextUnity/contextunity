"""
Editor UI Views — Products PIM endpoints (Oscar Products with variants & stock).
"""

import json as json_mod

from django.apps import apps
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Count

from ...harvester.models import DealerProduct, Dealer


def products_view(request):
    """
    Renders the Products PIM page with AG Grid.
    Shows Oscar Products (parents + standalone) with variant tree and stock.
    """
    Product = apps.get_model("catalogue", "Product")
    Category = apps.get_model("catalogue", "Category")

    stats = {
        "total": Product.objects.count(),
        "parents": Product.objects.filter(structure="parent").count(),
        "standalone": Product.objects.filter(structure="standalone").count(),
        "children": Product.objects.filter(structure="child").count(),
        "public": Product.objects.filter(is_public=True).count(),
        "categories": Category.objects.count(),
        "dealers": Dealer.objects.count(),
        "dealer_products": DealerProduct.objects.count(),
        "matched": DealerProduct.objects.filter(
            canonical_product__isnull=False
        ).count(),
    }

    return render(
        request,
        "pim/products/products.html",
        {"stats": stats, "pim_active": "products"},
    )


def products_api(request):
    """
    JSON API for the Products PIM grid.
    Returns Oscar Products with variant info and aggregated dealer stock.
    Supports server-side pagination, filtering, sorting.
    Param parentId: if set, returns children of that parent.
    """
    from django.db.models import Q

    Product = apps.get_model("catalogue", "Product")

    start_row = int(request.GET.get("startRow", 0))
    end_row = int(request.GET.get("endRow", 100))
    parent_id = request.GET.get("parentId")
    search = request.GET.get("search", "")
    structure_filter = request.GET.get("structure", "")
    brand_filter = request.GET.get("brand", "")
    category_filter = request.GET.get("category", "")
    sort_field = request.GET.get("sortField", "title")
    sort_order = request.GET.get("sortOrder", "asc")

    if parent_id:
        qs = Product.objects.filter(parent_id=parent_id).select_related(
            "parent", "product_class"
        )
    else:
        qs = Product.objects.filter(
            structure__in=["parent", "standalone"]
        ).select_related("product_class")

    # Annotate with children count
    qs = qs.annotate(num_children=Count("children"))

    # Filters
    if search:
        qs = qs.filter(
            Q(title__icontains=search)
            | Q(upc__icontains=search)
            | Q(manufacturer_sku__icontains=search)
        )
    if structure_filter:
        qs = qs.filter(structure=structure_filter)
    if brand_filter:
        qs = qs.filter(brand__name=brand_filter)
    if category_filter:
        qs = qs.filter(categories__name__icontains=category_filter)

    # Sorting
    sort_map = {
        "title": "title",
        "upc": "upc",
        "num_children": "num_children",
        "date_updated": "date_updated",
        "structure": "structure",
    }
    db_sort = sort_map.get(sort_field, "title")
    if sort_order == "desc":
        db_sort = f"-{db_sort}"
    qs = qs.order_by(db_sort)

    total_count = qs.count()
    products = qs[start_row:end_row]

    rows = []
    for p in products:
        # Get primary category
        cat = p.categories.first()

        # Get brand name
        brand_name = ""
        if hasattr(p, "brand") and p.brand_id:
            try:
                brand_name = p.brand.name
            except Exception:
                pass

        # Get dealer stock summary + price
        dealer_stock = {}
        total_stock = 0
        price = None
        for dp in DealerProduct.objects.filter(canonical_product=p).select_related(
            "dealer"
        ):
            dname = dp.dealer.code if dp.dealer else "?"
            qty = dp.quantity or 0
            dealer_stock[dname] = dealer_stock.get(dname, 0) + qty
            total_stock += qty
            if dp.price_retail_uah and price is None:
                price = float(dp.price_retail_uah)

        # Also aggregate children's stock for parent products
        if p.structure == "parent":
            child_ids = list(
                Product.objects.filter(parent=p).values_list("id", flat=True)
            )
            if child_ids:
                for dp in DealerProduct.objects.filter(
                    canonical_product_id__in=child_ids
                ).select_related("dealer"):
                    dname = dp.dealer.code if dp.dealer else "?"
                    qty = dp.quantity or 0
                    dealer_stock[dname] = dealer_stock.get(dname, 0) + qty
                    total_stock += qty
                    if dp.price_retail_uah and price is None:
                        price = float(dp.price_retail_uah)

        # Check if product has images
        has_images = p.images.exists()

        rows.append(
            {
                "id": p.id,
                "title": p.title,
                "upc": p.upc or "",
                "structure": p.structure,
                "brand": brand_name,
                "category": cat.name if cat else "",
                "num_children": p.num_children,
                "is_public": p.is_public,
                "total_stock": total_stock,
                "price": price,
                "dealer_stock": dealer_stock,
                "has_images": has_images,
                "date_updated": p.date_updated.isoformat() if p.date_updated else "",
            }
        )

    return JsonResponse({"rows": rows, "totalCount": total_count})


def products_detail_api(request, pk):
    """
    JSON API for a single Oscar Product detail.
    Returns full product info with all children (variants) and stock per dealer.
    """
    Product = apps.get_model("catalogue", "Product")
    product = get_object_or_404(Product, pk=pk)

    # Children (variants)
    children = []
    for child in Product.objects.filter(parent=product).order_by("title"):
        # Child attributes (color, size, etc.)
        attrs = {}
        for av in child.attribute_values.select_related("attribute"):
            attrs[av.attribute.name] = str(av.value_as_text or av.value)

        # Child dealer stock + linked stock details
        child_stock = {}
        child_total = 0
        child_linked_stock = []
        child_price = None
        child_sale_price = None
        for dp in DealerProduct.objects.filter(canonical_product=child).select_related(
            "dealer"
        ):
            dname = dp.dealer.code if dp.dealer else "?"
            qty = dp.quantity or 0
            child_stock[dname] = child_stock.get(dname, 0) + qty
            child_total += qty
            child_linked_stock.append(
                {
                    "id": dp.id,
                    "dealer": dname,
                    "sku": dp.sku or "",
                    "ean": dp.ean or "",
                    "name": dp.name[:60] if dp.name else "",
                    "quantity": qty,
                    "price": float(dp.price_retail_uah)
                    if dp.price_retail_uah
                    else None,
                    "sale_price": float(dp.price_sale_uah)
                    if dp.price_sale_uah
                    else None,
                }
            )
            if dp.price_retail_uah and child_price is None:
                child_price = float(dp.price_retail_uah)
            if dp.price_sale_uah and child_sale_price is None:
                child_sale_price = float(dp.price_sale_uah)

        # Child StockRecord (manual overrides)
        StockRecord = apps.get_model("partner", "StockRecord")
        child_sr = StockRecord.objects.filter(product=child).first()
        child_manual_price = (
            float(child_sr.price) if child_sr and child_sr.price else None
        )
        child_manual_stock = child_sr.num_in_stock if child_sr else None
        child_extra = getattr(child, "extra_attrs", {}) or {}
        if not isinstance(child_extra, dict):
            child_extra = {}
        child_manual_sale_price = float(child.sale_price) if child.sale_price else None
        child_stock_locked = bool(child_extra.get("stock_locked", False))

        # Child images (all)
        child_image_data = []
        for img in child.images.all():
            try:
                child_image_data.append({"id": img.id, "url": img.original.url})
            except Exception:
                pass

        # Child title_en from translations
        child_translations = getattr(child, "translations", {}) or {}
        if not isinstance(child_translations, dict):
            child_translations = {}
        child_title_en = ""
        if "en" in child_translations and isinstance(child_translations["en"], dict):
            child_title_en = child_translations["en"].get("title", "")
        elif "title" in child_translations and isinstance(
            child_translations["title"], dict
        ):
            child_title_en = child_translations["title"].get("en", "")

        children.append(
            {
                "id": child.id,
                "title": child.title,
                "title_en": child_title_en,
                "upc": child.upc or "",
                "attributes": attrs,
                "total_stock": child_total,
                "dealer_stock": child_stock,
                "linked_stock": child_linked_stock,
                "price": child_price,
                "sale_price": child_sale_price,
                "manual_price": child_manual_price,
                "manual_sale_price": child_manual_sale_price,
                "manual_stock": child_manual_stock,
                "image": child_image_data[0]["url"] if child_image_data else "",
                "images": child_image_data,
                "is_public": child.is_public,
                "stock_locked": child_stock_locked,
            }
        )

    # Parent attributes (with IDs for editing)
    # Deduplicate by name — prefer attributes from the product's own class
    attrs = {}
    attr_values_by_name = {}  # name → attr_value dict (best match)
    product_class_id = (
        getattr(product.product_class, "id", None) if product.product_class else None
    )
    for av in product.attribute_values.select_related("attribute__product_class"):
        val = str(av.value_as_text or av.value)
        name = av.attribute.name
        is_class_attr = bool(
            product_class_id and av.attribute.product_class_id == product_class_id
        )

        # Collect all translations (language-agnostic)
        attr_trans = getattr(av.attribute, "translations", {}) or {}
        val_trans = getattr(av, "translations", {}) or {}
        translations = {}  # {lang: {name: ..., value: ...}}
        all_langs = set()
        for lang, data in attr_trans.items():
            if isinstance(data, dict) and data.get("name"):
                all_langs.add(lang)
        for lang, data in val_trans.items():
            if isinstance(data, dict) and data.get("value_text"):
                all_langs.add(lang)
        for lang in all_langs:
            name_t = (
                attr_trans.get(lang, {}).get("name", "")
                if isinstance(attr_trans.get(lang), dict)
                else ""
            )
            value_t = (
                val_trans.get(lang, {}).get("value_text", "")
                if isinstance(val_trans.get(lang), dict)
                else ""
            )
            translations[lang] = {"name": name_t, "value": value_t}

        entry = {
            "id": av.id,
            "attribute_id": av.attribute.id,
            "name": name,
            "value": val,
            "type": av.attribute.type,
            "is_class_attr": is_class_attr,
            "translations": translations,
            # Shortcuts for template backward compatibility
            "name_en": translations.get("en", {}).get("name", ""),
            "value_en": translations.get("en", {}).get("value", ""),
        }
        # Keep the one from product's own class, or one with better translations
        existing = attr_values_by_name.get(name)
        if existing is None:
            attr_values_by_name[name] = entry
            attrs[name] = val
        elif is_class_attr and not existing.get("is_class_attr"):
            # This one belongs to the product's class — prefer it
            attr_values_by_name[name] = entry
            attrs[name] = val
        elif translations and not existing.get("translations"):
            # This one has translations — prefer it
            attr_values_by_name[name] = entry
            attrs[name] = val
    attr_values = list(attr_values_by_name.values())

    # For parent products: merge missing attrs from first child that has them
    if product.structure == "parent":
        for child in product.children.prefetch_related("attribute_values__attribute"):
            child_avs = child.attribute_values.select_related("attribute").all()
            if child_avs:
                seen = {av["name"] for av in attr_values}
                for cav in child_avs:
                    if cav.attribute.name not in seen:
                        val = str(cav.value_as_text or cav.value)
                        attrs[cav.attribute.name] = val
                        attr_values.append(
                            {
                                "id": cav.id,
                                "attribute_id": cav.attribute.id,
                                "name": cav.attribute.name,
                                "value": val,
                                "type": cav.attribute.type,
                                "from_child": True,
                            }
                        )
                        seen.add(cav.attribute.name)
                break

    # Parent dealer stock (direct) + linked stock list + price
    parent_stock = {}
    parent_total = 0
    parent_linked_stock = []
    parent_price = None
    for dp in DealerProduct.objects.filter(canonical_product=product).select_related(
        "dealer"
    ):
        dname = dp.dealer.code if dp.dealer else "?"
        qty = dp.quantity or 0
        parent_stock[dname] = parent_stock.get(dname, 0) + qty
        parent_total += qty
        parent_linked_stock.append(
            {
                "id": dp.id,
                "dealer": dname,
                "sku": dp.sku or "",
                "ean": dp.ean or "",
                "quantity": qty,
                "price": float(dp.price_retail_uah) if dp.price_retail_uah else None,
            }
        )
        if dp.price_retail_uah and parent_price is None:
            parent_price = float(dp.price_retail_uah)

    # Parent StockRecord (manual overrides)
    StockRecord = apps.get_model("partner", "StockRecord")
    parent_sr = StockRecord.objects.filter(product=product).first()
    parent_manual_price = (
        float(parent_sr.price) if parent_sr and parent_sr.price else None
    )
    parent_manual_stock = parent_sr.num_in_stock if parent_sr else None
    parent_extra = getattr(product, "extra_attrs", {}) or {}
    if not isinstance(parent_extra, dict):
        parent_extra = {}
    parent_manual_sale_price = float(product.sale_price) if product.sale_price else None
    parent_stock_locked = bool(parent_extra.get("stock_locked", False))

    # All dealers that have stock for this product or its children
    all_dealers = sorted(
        set(
            list(parent_stock.keys())
            + [d for c in children for d in c["dealer_stock"].keys()]
        )
    )

    # Categories (with IDs for editing)
    categories = [
        {"id": c.id, "name": c.full_name if hasattr(c, "full_name") else c.name}
        for c in product.categories.all()
    ]

    # Images
    image_data = []
    for img in product.images.all():
        try:
            image_data.append({"id": img.id, "url": img.original.url})
        except Exception:
            pass

    # Brand
    brand_name = ""
    brand_id = None
    if hasattr(product, "brand") and product.brand_id:
        try:
            brand_name = product.brand.name
            brand_id = product.brand_id
        except Exception:
            pass

    # Product class
    product_class_name = ""
    product_class_id = None
    if product.product_class:
        product_class_name = product.product_class.name
        product_class_id = product.product_class.id

    # i18n: translations JSON
    from src.core.translations import get_primary_language

    primary_lang = get_primary_language()  # e.g. "uk"

    translations = getattr(product, "translations", {}) or {}
    if not isinstance(translations, dict):
        translations = {}

    def _t(field, lang):
        """Get translated field value from translations JSON."""
        fd = translations.get(field, {})
        if isinstance(fd, dict):
            return fd.get(lang, "") or ""
        return ""

    title_en = _t("title", "en")
    desc_en = _t("description", "en")

    # SEO from extra_attrs
    extra = getattr(product, "extra_attrs", {}) or {}
    if not isinstance(extra, dict):
        extra = {}

    def _ea(key, lang=None):
        if lang is None:
            lang = primary_lang
        """Get extra_attrs multilingual value."""
        val = extra.get(key, {})
        if isinstance(val, dict):
            return val.get(lang, "") or val.get("ua", "") or ""
        return str(val) if val else ""

    # Also check extra_attrs.seo (PIM-saved format) as fallback
    seo_saved = extra.get("seo", {})
    if not isinstance(seo_saved, dict):
        seo_saved = {}

    seo_uk = {
        "meta_title": getattr(product, "meta_title", "")
        or _ea("meta_title", primary_lang)
        or seo_saved.get("title", ""),
        "meta_description": getattr(product, "meta_description", "")
        or _ea("meta_description", primary_lang)
        or seo_saved.get("description", ""),
        "meta_keywords": _ea("meta_keywords", primary_lang)
        or seo_saved.get("keywords", ""),
        "slug": product.slug or _t("slug", primary_lang),
    }
    seo_en = {
        "meta_title": _ea("meta_title", "en"),
        "meta_description": _ea("meta_description", "en"),
        "slug": _t("slug", "en"),
    }

    return JsonResponse(
        {
            "id": product.id,
            "title": product.title,
            "title_en": title_en,
            "upc": product.upc or "",
            "slug": product.slug or "",
            "structure": product.structure,
            "brand": brand_name,
            "brand_id": brand_id,
            "categories": categories,
            "attributes": attrs,
            "attr_values": attr_values,
            "product_class": product_class_name,
            "product_class_id": product_class_id,
            "is_public": product.is_public,
            "description": product.description or "",
            "description_en": desc_en,
            "total_stock": parent_total + sum(c["total_stock"] for c in children),
            "parent_stock": parent_stock,
            "parent_linked_stock": parent_linked_stock,
            "parent_price": parent_price,
            "manual_price": parent_manual_price,
            "manual_sale_price": parent_manual_sale_price,
            "manual_stock": parent_manual_stock,
            "stock_locked": parent_stock_locked,
            "images": image_data,
            "children": children,
            "all_dealers": all_dealers,
            "seo": seo_uk,
            "seo_en": seo_en,
            "translations": translations,
            "edit_url": f"/dashboard/catalogue/products/{product.id}/",
            "characteristics": extra.get("characteristics", {}),
            "site_urls": getattr(product, "site_urls", []) or [],
            "url_history": (getattr(product, "category_meta", {}) or {}).get(
                "url_history", []
            ),
            "harvester_id": getattr(product, "harvester_id", None),
            "manufacturer_sku": getattr(product, "manufacturer_sku", "") or "",
        }
    )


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

    # Update basic fields
    if "title" in data:
        product.title = data["title"]
    if "upc" in data:
        product.upc = data["upc"] or None
    if "description" in data:
        product.description = data["description"]
    if "is_public" in data:
        product.is_public = data["is_public"]

    # Update product class
    if "product_class_id" in data:
        ProductClass = apps.get_model("catalogue", "ProductClass")
        if data["product_class_id"]:
            try:
                product.product_class = ProductClass.objects.get(
                    pk=data["product_class_id"]
                )
            except ProductClass.DoesNotExist:
                pass
        else:
            product.product_class = None

    # Update brand
    if "brand_id" in data:
        WikiBrand = apps.get_model("src_wiki", "Brand")
        if data["brand_id"]:
            try:
                product.brand = WikiBrand.objects.get(pk=data["brand_id"])
            except WikiBrand.DoesNotExist:
                pass
        else:
            product.brand = None

    # Update categories
    if "category_ids" in data:
        Category = apps.get_model("catalogue", "Category")
        cats = Category.objects.filter(id__in=data["category_ids"])
        product.categories.set(cats)

    # Update translations
    from src.core.translations import get_primary_language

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

    # Update SEO (primary language)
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

    # Update SEO EN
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

    # Update attributes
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
def products_image_upload_api(request, pk):
    """Upload images to an Oscar Product (variant or parent)."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    Product = apps.get_model("catalogue", "Product")
    ProductImage = apps.get_model("catalogue", "ProductImage")

    try:
        product = Product.objects.get(pk=pk)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    files = request.FILES.getlist("images")
    if not files:
        return JsonResponse({"error": "No files"}, status=400)

    max_order = ProductImage.objects.filter(product=product).count()
    created = 0
    for f in files:
        ProductImage.objects.create(
            product=product,
            original=f,
            display_order=max_order,
        )
        max_order += 1
        created += 1

    return JsonResponse({"ok": True, "created": created})


@csrf_exempt
def products_image_url_upload_api(request, pk):
    """Download an image from URL and attach it to a Product."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    import requests as http_requests
    from django.core.files.base import ContentFile

    Product = apps.get_model("catalogue", "Product")
    ProductImage = apps.get_model("catalogue", "ProductImage")

    try:
        product = Product.objects.get(pk=pk)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    url = data.get("url", "").strip()
    if not url:
        return JsonResponse({"error": "url required"}, status=400)

    try:
        resp = http_requests.get(url, timeout=15, stream=True)
        resp.raise_for_status()
    except Exception as e:
        return JsonResponse({"error": f"Failed to download: {e}"}, status=400)

    content_type = resp.headers.get("content-type", "")
    if not content_type.startswith("image/"):
        return JsonResponse({"error": f"Not an image: {content_type}"}, status=400)

    # Extract filename from URL
    from urllib.parse import urlparse
    import os

    parsed = urlparse(url)
    filename = os.path.basename(parsed.path) or "image.jpg"

    max_order = ProductImage.objects.filter(product=product).count()
    img_obj = ProductImage(product=product, display_order=max_order)
    img_obj.original.save(filename, ContentFile(resp.content), save=True)

    return JsonResponse({"ok": True, "id": img_obj.id})


@csrf_exempt
def products_image_delete_api(request, pk):
    """Delete an image from an Oscar Product by index or image_id."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    Product = apps.get_model("catalogue", "Product")
    ProductImage = apps.get_model("catalogue", "ProductImage")

    try:
        product = Product.objects.get(pk=pk)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    # Support deletion by image_id (preferred) or index (legacy)
    image_id = data.get("image_id")
    if image_id:
        try:
            img = ProductImage.objects.get(pk=image_id, product=product)
            img.delete()
            return JsonResponse({"ok": True})
        except ProductImage.DoesNotExist:
            return JsonResponse({"error": "Image not found"}, status=404)

    index = data.get("index")
    if index is None:
        return JsonResponse({"error": "index or image_id required"}, status=400)

    images = list(
        ProductImage.objects.filter(product=product).order_by("display_order", "id")
    )
    if 0 <= index < len(images):
        images[index].delete()
        return JsonResponse({"ok": True})

    return JsonResponse({"error": "Invalid index"}, status=400)


@csrf_exempt
def products_image_reorder_api(request, pk):
    """Reorder images of a product by setting display_order.

    POST body: {"image_ids": [42, 15, 23, ...]}
    The order in the list determines display_order (0, 1, 2, ...).
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    Product = apps.get_model("catalogue", "Product")
    ProductImage = apps.get_model("catalogue", "ProductImage")

    try:
        product = Product.objects.get(pk=pk)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    image_ids = data.get("image_ids", [])
    if not image_ids:
        return JsonResponse({"error": "image_ids required"}, status=400)

    # Update display_order for each image
    for order, img_id in enumerate(image_ids):
        ProductImage.objects.filter(pk=img_id, product=product).update(
            display_order=order
        )

    return JsonResponse({"ok": True})


def products_options_api(request):
    """
    Returns options for catalog editing dropdowns: brands, categories, product classes, attributes.
    """
    WikiBrand = apps.get_model("src_wiki", "Brand")
    Category = apps.get_model("catalogue", "Category")
    ProductClass = apps.get_model("catalogue", "ProductClass")
    ProductAttribute = apps.get_model("catalogue", "ProductAttribute")

    brands = [
        {"id": b.id, "name": b.name} for b in WikiBrand.objects.all().order_by("name")
    ]
    categories = [
        {"id": c.id, "name": c.full_name if hasattr(c, "full_name") else c.name}
        for c in Category.objects.all().order_by("name")
    ]
    product_classes = [
        {"id": pc.id, "name": pc.name}
        for pc in ProductClass.objects.all().order_by("name")
    ]
    attributes = [
        {
            "id": a.id,
            "name": a.name,
            "type": a.type,
            "product_class_id": a.product_class_id,
            "product_class_name": a.product_class.name if a.product_class else None,
        }
        for a in ProductAttribute.objects.select_related("product_class")
        .all()
        .order_by("product_class__name", "name")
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
    """Create a new ProductAttribute, optionally assigned to a product class.

    POST body: {"name": "Weight", "type": "text", "product_class_id": 5}
    If product_class_id is provided, the attribute is assigned to that class.
    Returns the new attribute.
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    import json

    data = json.loads(request.body)
    name = data.get("name", "").strip()
    if not name:
        return JsonResponse({"error": "Name required"}, status=400)

    attr_type = data.get("type", "text")
    product_class_id = data.get("product_class_id")

    ProductAttribute = apps.get_model("catalogue", "ProductAttribute")
    ProductClass = apps.get_model("catalogue", "ProductClass")

    # Generate code from name
    import re
    from django.utils.text import slugify

    code = slugify(name).replace("-", "_")
    # Ensure code starts with a letter
    if code and code[0].isdigit():
        code = "attr_" + code
    if not code:
        code = "attr_" + str(ProductAttribute.objects.count())

    # Check if code exists for this product class
    pc = None
    if product_class_id:
        try:
            pc = ProductClass.objects.get(pk=product_class_id)
        except ProductClass.DoesNotExist:
            return JsonResponse({"error": "Product class not found"}, status=404)

    # Ensure unique code within product_class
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
    """Assign an existing attribute to a product class.

    POST body: {"attribute_id": 42, "product_class_id": 5}

    Since Oscar requires unique (code, product_class), if the attribute
    already has a different product_class, we create a copy for the new class.
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    import json

    data = json.loads(request.body)
    attribute_id = data.get("attribute_id")
    product_class_id = data.get("product_class_id")

    if not attribute_id or not product_class_id:
        return JsonResponse(
            {"error": "attribute_id and product_class_id required"}, status=400
        )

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

    # If attr already belongs to this class, nothing to do
    if attr.product_class_id == pc.id:
        return JsonResponse({"ok": True, "message": "Already assigned"})

    # If attr has no product_class (global), assign it directly
    if attr.product_class is None:
        # Check if code is unique in this product class
        if not ProductAttribute.objects.filter(
            code=attr.code, product_class=pc
        ).exists():
            attr.product_class = pc
            attr.save(update_fields=["product_class"])
            return JsonResponse({"ok": True, "attribute_id": attr.id})

    # Otherwise, create a copy for this product class
    if not ProductAttribute.objects.filter(code=attr.code, product_class=pc).exists():
        new_attr = ProductAttribute.objects.create(
            name=attr.name,
            code=attr.code,
            type=attr.type,
            product_class=pc,
        )
        return JsonResponse(
            {"ok": True, "attribute_id": new_attr.id, "created_copy": True}
        )

    # Already exists for this class
    existing = ProductAttribute.objects.get(code=attr.code, product_class=pc)
    return JsonResponse(
        {"ok": True, "attribute_id": existing.id, "already_exists": True}
    )


@csrf_exempt
def products_sync_attributes_api(request):
    """Trigger product attribute sync from channel characteristics stored in extra_attrs.

    Runs within the Django process which has DB access.
    POST /pim/products/api/sync-attributes/?limit=100
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    import os

    sync_path = os.getenv("CONTEXTCOMMERCE_SYNC_PRODUCTS_PATH")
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


@csrf_exempt
def products_image_move_api(request, pk):
    """Move an image from one product to another.

    POST body: {"image_id": 123, "target_product_id": 456}
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    ProductImage = apps.get_model("catalogue", "ProductImage")

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    image_id = data.get("image_id")
    target_id = data.get("target_product_id")
    if not image_id or not target_id:
        return JsonResponse(
            {"error": "image_id and target_product_id required"}, status=400
        )

    Product = apps.get_model("catalogue", "Product")
    try:
        target = Product.objects.get(pk=target_id)
        img = ProductImage.objects.get(pk=image_id)
    except (Product.DoesNotExist, ProductImage.DoesNotExist):
        return JsonResponse({"error": "Not found"}, status=404)

    max_order = ProductImage.objects.filter(product=target).count()
    img.product = target
    img.display_order = max_order
    img.save()

    return JsonResponse({"ok": True})


@csrf_exempt
def products_variant_add_api(request, pk):
    """Create a new child variant under parent product pk.

    POST body: {"title": "...", "upc": "..."} (optional fields)
    """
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

    # If parent was standalone, convert to parent
    if parent.structure == "standalone":
        parent.structure = "parent"
        parent.save(update_fields=["structure"])

    # Optionally link a DealerProduct immediately
    dp_id = data.get("dealer_product_id")
    if dp_id:
        try:
            dp = DealerProduct.objects.get(pk=dp_id)
            dp.canonical_product = child
            dp.save(update_fields=["canonical_product"])

            # Sync price/stock from dealer product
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
            pass  # Silently skip if DP not found

    return JsonResponse({"ok": True, "id": child.id, "title": child.title})


@csrf_exempt
def products_variant_delete_api(request, pk):
    """Delete a child variant product.

    POST /pim/products/api/<pk>/variant/delete/
    """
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

    # If parent now has no children, convert back to standalone
    if parent and not parent.children.exists():
        parent.structure = "standalone"
        parent.save(update_fields=["structure"])

    return JsonResponse({"ok": True})


def products_stock_search_api(request):
    """Search DealerProducts for quick linking.

    GET /pim/products/api/stock-search/?q=query&limit=20
    """
    from django.db.models import Q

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
    """Link or unlink a DealerProduct to an Oscar Product.

    POST body: {"dealer_product_id": 123, "action": "link"/"unlink"}
    """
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

        # Auto-fill UPC and title from dealer product if empty
        product_fields_to_update = []
        if not product.upc and dp.sku:
            product.upc = dp.sku
            product_fields_to_update.append("upc")
        if dp.name and (not product.title or product.title.endswith("— variant")):
            product.title = dp.name
            product_fields_to_update.append("title")
        if product_fields_to_update:
            product.save(update_fields=product_fields_to_update)

        # If stock is NOT locked, sync price/stock from dealer product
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
            # Aggregate total stock from ALL linked dealer products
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

            # Update sale_price on product
            if best_sale_price is not None:
                product.sale_price = best_sale_price
                product.save(update_fields=["sale_price"])

    elif action == "unlink":
        dp.canonical_product = None
        dp.save(update_fields=["canonical_product"])

        # If stock is NOT locked, recalculate from remaining linked DPs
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
    """Save manual price, sale_price, stock for a product or variant.

    POST body: {"price": 1234.56, "sale_price": 1200.00, "stock": 10}
    All fields optional — only provided fields are updated.
    Uses Oscar StockRecord for price + num_in_stock.
    Stores sale_price in Product.extra_attrs['sale_price'].

    Pricing semantics:
    - price = retail price (normal/base price)
    - sale_price = discounted price (lower, when on promotion)

    Also accepts legacy 'old_price' key for backward compatibility.
    """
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

    # Get or create StockRecord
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

    # sale_price → Product.sale_price column (also accept legacy "old_price" key)
    sale_price_key = (
        "sale_price"
        if "sale_price" in data
        else ("old_price" if "old_price" in data else None)
    )
    if sale_price_key:
        val = data[sale_price_key]
        if val in (None, "", "—"):
            product.sale_price = None
        else:
            product.sale_price = float(val)
        product.save(update_fields=["sale_price"])

        # Clean up legacy extra_attrs key if present
        extra = getattr(product, "extra_attrs", {}) or {}
        if isinstance(extra, dict) and "old_price" in extra:
            extra.pop("old_price", None)
            product.extra_attrs = extra
            product.save(update_fields=["extra_attrs"])

    # stock_locked stays in extra_attrs (it's a UI-only flag)
    if "stock_locked" in data:
        extra = getattr(product, "extra_attrs", {}) or {}
        if not isinstance(extra, dict):
            extra = {}
        extra["stock_locked"] = bool(data["stock_locked"])
        product.extra_attrs = extra
        product.save(update_fields=["extra_attrs"])

    return JsonResponse({"ok": True})
