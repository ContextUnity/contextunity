from django.apps import apps
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

from src.harvester.models import Dealer, DealerProduct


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
        "matched": DealerProduct.objects.filter(canonical_product__isnull=False).count(),
    }
    stats["catalog"] = stats["standalone"] + stats["parents"]
    stats["with_price"] = Product.objects.filter(stockrecords__isnull=False).distinct().count()
    stats["price_pct"] = round(stats["with_price"] * 100 / stats["total"]) if stats["total"] else 0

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
        qs = Product.objects.filter(parent_id=parent_id).select_related("parent", "product_class")
    else:
        qs = Product.objects.filter(structure__in=["parent", "standalone"]).select_related("product_class")

    qs = qs.annotate(num_children=Count("children"))

    if search:
        qs = qs.filter(Q(title__icontains=search) | Q(upc__icontains=search) | Q(manufacturer_sku__icontains=search))
    if structure_filter:
        qs = qs.filter(structure=structure_filter)
    if brand_filter:
        qs = qs.filter(brand__name=brand_filter)
    if category_filter:
        qs = qs.filter(categories__name__icontains=category_filter)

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
        cat = p.categories.first()
        brand_name = ""
        if hasattr(p, "brand") and p.brand_id:
            try:
                brand_name = p.brand.name
            except Exception:
                pass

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

        if p.structure == "parent":
            child_ids = list(Product.objects.filter(parent=p).values_list("id", flat=True))
            if child_ids:
                for dp in DealerProduct.objects.filter(canonical_product_id__in=child_ids).select_related("dealer"):
                    dname = dp.dealer.code if dp.dealer else "?"
                    qty = dp.quantity or 0
                    dealer_stock[dname] = dealer_stock.get(dname, 0) + qty
                    total_stock += qty
                    if dp.price_retail_uah and price is None:
                        price = float(dp.price_retail_uah)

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

    children = []
    for child in Product.objects.filter(parent=product).order_by("title"):
        attrs = {}
        for av in child.attribute_values.select_related("attribute"):
            attrs[av.attribute.name] = str(av.value_as_text or av.value)

        child_stock = {}
        child_total = 0
        child_linked_stock = []
        child_price = None
        child_sale_price = None
        for dp in DealerProduct.objects.filter(canonical_product=child).select_related("dealer"):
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
                    "price": float(dp.price_retail_uah) if dp.price_retail_uah else None,
                    "sale_price": float(dp.price_sale_uah) if dp.price_sale_uah else None,
                }
            )
            if dp.price_retail_uah and child_price is None:
                child_price = float(dp.price_retail_uah)
            if dp.price_sale_uah and child_sale_price is None:
                child_sale_price = float(dp.price_sale_uah)

        StockRecord = apps.get_model("partner", "StockRecord")
        child_sr = StockRecord.objects.filter(product=child).first()
        child_manual_price = float(child_sr.price) if child_sr and child_sr.price else None
        child_manual_stock = child_sr.num_in_stock if child_sr else None
        child_extra = getattr(child, "extra_attrs", {}) or {}
        if not isinstance(child_extra, dict):
            child_extra = {}
        child_manual_sale_price = float(child.sale_price) if child.sale_price else None
        child_stock_locked = bool(child_extra.get("stock_locked", False))

        child_image_data = []
        for img in child.images.all():
            try:
                child_image_data.append({"id": img.id, "url": img.original.url})
            except Exception:
                pass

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

    attrs = {}
    attr_values_by_name = {}
    product_class_id = getattr(product.product_class, "id", None) if product.product_class else None
    for av in product.attribute_values.select_related("attribute__product_class"):
        val = str(av.value_as_text or av.value)
        name = av.attribute.name
        is_class_attr = bool(product_class_id and av.attribute.product_class_id == product_class_id)

        attr_trans = getattr(av.attribute, "translations", {}) or {}
        val_trans = getattr(av, "translations", {}) or {}
        translations = {}
        all_langs = set()
        for lang, data in attr_trans.items():
            if isinstance(data, dict) and data.get("name"):
                all_langs.add(lang)
        for lang, data in val_trans.items():
            if isinstance(data, dict) and data.get("value_text"):
                all_langs.add(lang)
        for lang in all_langs:
            name_t = attr_trans.get(lang, {}).get("name", "") if isinstance(attr_trans.get(lang), dict) else ""
            value_t = val_trans.get(lang, {}).get("value_text", "") if isinstance(val_trans.get(lang), dict) else ""
            translations[lang] = {"name": name_t, "value": value_t}

        entry = {
            "id": av.id,
            "attribute_id": av.attribute.id,
            "name": name,
            "value": val,
            "type": av.attribute.type,
            "is_class_attr": is_class_attr,
            "translations": translations,
            "name_en": translations.get("en", {}).get("name", ""),
            "value_en": translations.get("en", {}).get("value", ""),
        }
        existing = attr_values_by_name.get(name)
        if existing is None:
            attr_values_by_name[name] = entry
            attrs[name] = val
        elif is_class_attr and not existing.get("is_class_attr"):
            attr_values_by_name[name] = entry
            attrs[name] = val
        elif translations and not existing.get("translations"):
            attr_values_by_name[name] = entry
            attrs[name] = val
    attr_values = list(attr_values_by_name.values())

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

    parent_stock = {}
    parent_total = 0
    parent_linked_stock = []
    parent_price = None
    for dp in DealerProduct.objects.filter(canonical_product=product).select_related("dealer"):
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

    StockRecord = apps.get_model("partner", "StockRecord")
    parent_sr = StockRecord.objects.filter(product=product).first()
    parent_manual_price = float(parent_sr.price) if parent_sr and parent_sr.price else None
    parent_manual_stock = parent_sr.num_in_stock if parent_sr else None
    parent_extra = getattr(product, "extra_attrs", {}) or {}
    if not isinstance(parent_extra, dict):
        parent_extra = {}
    parent_manual_sale_price = float(product.sale_price) if product.sale_price else None
    parent_stock_locked = bool(parent_extra.get("stock_locked", False))

    all_dealers = sorted(set(list(parent_stock.keys()) + [d for c in children for d in c["dealer_stock"].keys()]))

    categories = [
        {"id": c.id, "name": c.full_name if hasattr(c, "full_name") else c.name} for c in product.categories.all()
    ]

    image_data = []
    for img in product.images.all():
        try:
            image_data.append({"id": img.id, "url": img.original.url})
        except Exception:
            pass

    brand_name = ""
    brand_id = None
    if hasattr(product, "brand") and product.brand_id:
        try:
            brand_name = product.brand.name
            brand_id = product.brand_id
        except Exception:
            pass

    product_class_name = ""
    product_class_id = None
    if product.product_class:
        product_class_name = product.product_class.name
        product_class_id = product.product_class.id

    from src.core.translations import get_primary_language

    primary_lang = get_primary_language()

    translations = getattr(product, "translations", {}) or {}
    if not isinstance(translations, dict):
        translations = {}

    def _t(field, lang):
        fd = translations.get(field, {})
        if isinstance(fd, dict):
            return fd.get(lang, "") or ""
        return ""

    title_en = _t("title", "en")
    desc_en = _t("description", "en")

    extra = getattr(product, "extra_attrs", {}) or {}
    if not isinstance(extra, dict):
        extra = {}

    def _ea(key, lang=None):
        if lang is None:
            lang = primary_lang
        val = extra.get(key, {})
        if isinstance(val, dict):
            return val.get(lang, "") or val.get("ua", "") or ""
        return str(val) if val else ""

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
        "meta_keywords": _ea("meta_keywords", primary_lang) or seo_saved.get("keywords", ""),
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
            "url_history": (getattr(product, "category_meta", {}) or {}).get("url_history", []),
            "harvester_id": getattr(product, "harvester_id", None),
            "manufacturer_sku": getattr(product, "manufacturer_sku", "") or "",
        }
    )
