"""URL Redirect Middleware for Product URL History.

Handles 301 redirects when product's primary category changes.
Old URLs are stored in Product.category_meta["url_history"].
"""

from django.http import HttpResponsePermanentRedirect
from django.core.cache import cache


class ProductURLRedirectMiddleware:
    """Handle 301 redirects for old product URLs.
    
    When a product's primary category changes, the old URL is saved
    in Product.category_meta["url_history"]. This middleware checks
    404 responses against that history and redirects if found.
    
    Uses caching to minimize database hits.
    """
    
    CACHE_TIMEOUT = 60 * 60  # 1 hour
    CACHE_NEGATIVE_TIMEOUT = 60 * 5  # 5 minutes for non-matches
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        response = self.get_response(request)
        
        # Only check 404 responses
        if response.status_code != 404:
            return response
        
        # Skip admin, static, media URLs
        path = request.path
        if path.startswith(('/admin/', '/static/', '/media/', '/_/')):
            return response
        
        # Check for redirect
        new_url = self._find_redirect(path)
        if new_url:
            return HttpResponsePermanentRedirect(new_url)
        
        return response
    
    def _find_redirect(self, path: str) -> str | None:
        """Find redirect URL for given path.
        
        Checks cache first, then database.
        """
        cache_key = f"product_url_redirect:{path}"
        
        # Check cache
        cached = cache.get(cache_key)
        if cached is not None:
            return cached if cached else None
        
        # Query database
        new_url = self._query_redirect(path)
        
        # Cache result (including negative results)
        timeout = self.CACHE_TIMEOUT if new_url else self.CACHE_NEGATIVE_TIMEOUT
        cache.set(cache_key, new_url or "", timeout)
        
        return new_url
    
    def _query_redirect(self, path: str) -> str | None:
        """Query database for redirect.
        
        Uses PostgreSQL JSON containment query.
        """
        try:
            from src.catalogue.models import Product
            
            # Find product with this path in URL history
            # PostgreSQL: category_meta->'url_history' @> '[{"path": "/..."}]'
            product = Product.objects.filter(
                category_meta__url_history__contains=[{"path": path}]
            ).first()
            
            if product:
                return product.get_absolute_url()
            
        except Exception:
            # Don't break the site if query fails
            pass
        
        return None


class CategoryURLRedirectMiddleware:
    """Handle 301 redirects for old category URLs.
    
    Similar to ProductURLRedirectMiddleware but for categories.
    Categories can also be moved/renamed.
    
    TODO: Implement if category URL history is needed.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        return self.get_response(request)
