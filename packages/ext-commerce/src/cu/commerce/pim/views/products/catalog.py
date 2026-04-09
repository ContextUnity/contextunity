from django.apps import apps
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import render

from cu.commerce.harvester.models import Dealer, DealerProduct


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
