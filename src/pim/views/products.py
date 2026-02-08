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

    return render(request, "pim/products/products.html", {"stats": stats, "pim_active": "products"})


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
        for dp in DealerProduct.objects.filter(canonical_product=p).select_related("dealer"):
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
        child_old_price = None
        for dp in DealerProduct.objects.filter(canonical_product=child).select_related("dealer"):
            dname = dp.dealer.code if dp.dealer else "?"
            qty = dp.quantity or 0
            child_stock[dname] = child_stock.get(dname, 0) + qty
            child_total += qty
            child_linked_stock.append({
                "id": dp.id,
                "dealer": dname,
                "sku": dp.sku or "",
                "ean": dp.ean or "",
                "name": dp.name[:60] if dp.name else "",
                "quantity": qty,
                "price": float(dp.price_retail_uah) if dp.price_retail_uah else None,
                "old_price": float(dp.price_sale_uah) if dp.price_sale_uah else None,
            })
            if dp.price_retail_uah and child_price is None:
                child_price = float(dp.price_retail_uah)
            if dp.price_sale_uah and child_old_price is None:
                child_old_price = float(dp.price_sale_uah)

        # Child StockRecord (manual overrides)
        StockRecord = apps.get_model("partner", "StockRecord")
        child_sr = StockRecord.objects.filter(product=child).first()
        child_manual_price = float(child_sr.price) if child_sr and child_sr.price else None
        child_manual_stock = child_sr.num_in_stock if child_sr else None
        child_extra = getattr(child, "extra_attrs", {}) or {}
        if not isinstance(child_extra, dict):
            child_extra = {}
        child_manual_old_price = child_extra.get("old_price")
        if child_manual_old_price is not None:
            child_manual_old_price = float(child_manual_old_price)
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
        elif "title" in child_translations and isinstance(child_translations["title"], dict):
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
                "old_price": child_old_price,
                "manual_price": child_manual_price,
                "manual_old_price": child_manual_old_price,
                "manual_stock": child_manual_stock,
                "image": child_image_data[0]["url"] if child_image_data else "",
                "images": child_image_data,
                "is_public": child.is_public,
                "stock_locked": child_stock_locked,
            }
        )

    # Parent attributes (with IDs for editing)
    attrs = {}
    attr_values = []
    for av in product.attribute_values.select_related("attribute"):
        val = str(av.value_as_text or av.value)
        attrs[av.attribute.name] = val
        attr_values.append({
            "id": av.id,
            "attribute_id": av.attribute.id,
            "name": av.attribute.name,
            "value": val,
            "type": av.attribute.type,
        })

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
                        attr_values.append({
                            "id": cav.id,
                            "attribute_id": cav.attribute.id,
                            "name": cav.attribute.name,
                            "value": val,
                            "type": cav.attribute.type,
                            "from_child": True,
                        })
                        seen.add(cav.attribute.name)
                break

    # Parent dealer stock (direct) + linked stock list + price
    parent_stock = {}
    parent_total = 0
    parent_linked_stock = []
    parent_price = None
    for dp in DealerProduct.objects.filter(canonical_product=product).select_related("dealer"):
        dname = dp.dealer.code if dp.dealer else "?"
        qty = dp.quantity or 0
        parent_stock[dname] = parent_stock.get(dname, 0) + qty
        parent_total += qty
        parent_linked_stock.append({
            "id": dp.id,
            "dealer": dname,
            "sku": dp.sku or "",
            "ean": dp.ean or "",
            "quantity": qty,
            "price": float(dp.price_retail_uah) if dp.price_retail_uah else None,
        })
        if dp.price_retail_uah and parent_price is None:
            parent_price = float(dp.price_retail_uah)

    # Parent StockRecord (manual overrides)
    StockRecord = apps.get_model("partner", "StockRecord")
    parent_sr = StockRecord.objects.filter(product=product).first()
    parent_manual_price = float(parent_sr.price) if parent_sr and parent_sr.price else None
    parent_manual_stock = parent_sr.num_in_stock if parent_sr else None
    parent_extra = getattr(product, "extra_attrs", {}) or {}
    if not isinstance(parent_extra, dict):
        parent_extra = {}
    parent_manual_old_price = parent_extra.get("old_price")
    if parent_manual_old_price is not None:
        parent_manual_old_price = float(parent_manual_old_price)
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

    def _ea(key, lang="uk"):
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
        "meta_title": getattr(product, "meta_title", "") or _ea("meta_title", "uk") or seo_saved.get("title", ""),
        "meta_description": getattr(product, "meta_description", "") or _ea("meta_description", "uk") or seo_saved.get("description", ""),
        "meta_keywords": _ea("meta_keywords", "uk") or seo_saved.get("keywords", ""),
        "slug": product.slug or _t("slug", "uk"),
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
            "manual_old_price": parent_manual_old_price,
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
            "url_history": (getattr(product, "category_meta", {}) or {}).get("url_history", []),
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
                product.product_class = ProductClass.objects.get(pk=data["product_class_id"])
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
    translations = product.translations or {}
    if not isinstance(translations, dict):
        translations = {}

    def _set_t(field, lang, value):
        if field not in translations or not isinstance(translations[field], dict):
            translations[field] = {}
        translations[field][lang] = value

    if "title" in data:
        _set_t("title", "uk", data["title"])
    if "title_en" in data:
        _set_t("title", "en", data["title_en"])
    if "description" in data:
        _set_t("description", "uk", data["description"])
    if "description_en" in data:
        _set_t("description", "en", data["description_en"])

    # Update SEO (uk)
    if "seo" in data:
        extra = product.extra_attrs or {}
        if not isinstance(extra, dict):
            extra = {}
        seo_data = data["seo"]
        for key in ("meta_title", "meta_description", "meta_keywords"):
            if key not in extra or not isinstance(extra.get(key), dict):
                extra[key] = {}
            extra[key]["uk"] = seo_data.get(key, "")
        product.extra_attrs = extra
        product.meta_title = (seo_data.get("meta_title", "") or "")[:255]
        product.meta_description = seo_data.get("meta_description", "") or ""
        if seo_data.get("slug"):
            product.slug = seo_data["slug"]
            _set_t("slug", "uk", seo_data["slug"])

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

    images = list(ProductImage.objects.filter(product=product).order_by("display_order", "id"))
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
        ProductImage.objects.filter(pk=img_id, product=product).update(display_order=order)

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
        {"id": b.id, "name": b.name}
        for b in WikiBrand.objects.all().order_by("name")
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
        {"id": a.id, "name": a.name, "type": a.type, "product_class_id": a.product_class_id}
        for a in ProductAttribute.objects.select_related("product_class").all().order_by("product_class__name", "name")
    ]

    return JsonResponse({
        "brands": brands,
        "categories": categories,
        "product_classes": product_classes,
        "attributes": attributes,
    })


@csrf_exempt
def products_sync_attributes_api(request):
    """Trigger product attribute sync from Horoshop characteristics stored in extra_attrs.

    Runs within the Django process which has DB access.
    POST /pim/products/api/sync-attributes/?limit=100
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    import sys
    sys.path.insert(0, "/home/oleksii/Projects/cu/projects/traverse")

    try:
        from connectors.sync_products import sync_product_attributes
        limit = int(request.GET.get("limit", 0)) or None
        result = sync_product_attributes(limit=limit)
        return JsonResponse({
            "ok": True,
            "created": result.created,
            "updated": result.updated,
            "skipped": result.skipped,
            "errors": result.errors[:20],
            "summary": str(result),
        })
    except Exception as e:
        import traceback
        return JsonResponse({
            "ok": False,
            "error": str(e),
            "traceback": traceback.format_exc(),
        }, status=500)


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
        return JsonResponse({"error": "image_id and target_product_id required"}, status=400)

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
                extra = getattr(child, "extra_attrs", {}) or {}
                if not isinstance(extra, dict):
                    extra = {}
                extra["old_price"] = float(dp.price_sale_uah)
                child.extra_attrs = extra
                child.save(update_fields=["extra_attrs"])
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

    qs = DealerProduct.objects.select_related("dealer").filter(
        Q(name__icontains=q) | Q(sku__icontains=q) | Q(ean__icontains=q)
    ).order_by("-updated_at")[:limit]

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
        if dp.name and (
            not product.title
            or product.title.endswith("— variant")
        ):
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
            best_old_price = None
            for linked_dp in DealerProduct.objects.filter(canonical_product=product):
                total_qty += linked_dp.quantity or 0
                if linked_dp.price_retail_uah and best_price is None:
                    best_price = float(linked_dp.price_retail_uah)
                if linked_dp.price_sale_uah and best_old_price is None:
                    best_old_price = float(linked_dp.price_sale_uah)

            sr.num_in_stock = total_qty
            if best_price is not None:
                sr.price = best_price
            sr.save()

            # Update old_price in extra_attrs
            if best_old_price is not None:
                extra["old_price"] = best_old_price
                product.extra_attrs = extra
                product.save(update_fields=["extra_attrs"])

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
                remaining_dps = DealerProduct.objects.filter(
                    canonical_product=product
                )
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
    """Save manual price, old_price, stock for a product or variant.

    POST body: {"price": 1234.56, "old_price": 1500.00, "stock": 10}
    All fields optional — only provided fields are updated.
    Uses Oscar StockRecord for price + num_in_stock.
    Stores old_price in Product.extra_attrs['old_price'].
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

    # old_price → extra_attrs
    extra_changed = False
    extra = getattr(product, "extra_attrs", {}) or {}
    if not isinstance(extra, dict):
        extra = {}

    if "old_price" in data:
        val = data["old_price"]
        if val in (None, "", "—"):
            extra.pop("old_price", None)
        else:
            extra["old_price"] = float(val)
        extra_changed = True

    if "stock_locked" in data:
        extra["stock_locked"] = bool(data["stock_locked"])
        extra_changed = True

    if extra_changed:
        product.extra_attrs = extra
        product.save(update_fields=["extra_attrs"])

    return JsonResponse({"ok": True})
