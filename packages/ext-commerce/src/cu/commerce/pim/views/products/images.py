import json as json_mod

from django.apps import apps
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt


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
    """Download an image from URL, convert to WebP, and attach to a Product."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    from cu.commerce.core.images import ImageProcessor, seo_filename

    Product = apps.get_model("catalogue", "Product")
    ProductImage = apps.get_model("catalogue", "ProductImage")

    try:
        product = Product.objects.select_related("brand").get(pk=pk)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    try:
        data = json_mod.loads(request.body)
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    url = data.get("url", "").strip()
    if not url:
        return JsonResponse({"error": "url required"}, status=400)

    result = ImageProcessor.from_url(url)
    if not result:
        return JsonResponse({"error": "Failed to download or process image"}, status=400)

    max_order = ProductImage.objects.filter(product=product).count()
    brand_name = product.brand.name if product.brand else ""
    path = seo_filename(brand_name, product.title or "", product.upc or str(pk), index=max_order)
    filename = path.rsplit("/", 1)[-1]

    img_obj = ProductImage(product=product, display_order=max_order)
    img_obj.original.save(filename, result.as_content_file(filename), save=True)

    return JsonResponse({"ok": True, "id": img_obj.id, "url": img_obj.original.url})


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
    """Reorder images of a product by setting display_order."""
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

    for order, img_id in enumerate(image_ids):
        ProductImage.objects.filter(pk=img_id, product=product).update(display_order=order)

    return JsonResponse({"ok": True})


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
