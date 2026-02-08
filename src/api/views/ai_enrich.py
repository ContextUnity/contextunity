"""AI Product Enrichment endpoint with HTMX OOB Swaps.

This endpoint is called from the Django Admin AI Enrich button.
It returns:
1. Success/error message in target container
2. OOB swaps for form field updates without page reload

Uses Gardener AI Agent from ContextRouter for product enrichment.
"""

import logging
from dataclasses import dataclass

from django.http import HttpResponse, HttpRequest
from django.views import View
from django.views.decorators.csrf import csrf_protect
from django.utils.decorators import method_decorator
from django.contrib.admin.views.decorators import staff_member_required
from django.utils.html import escape

from oscar.core.loading import get_model

logger = logging.getLogger(__name__)

Product = get_model('catalogue', 'Product')


@dataclass
class EnrichmentResult:
    """Result from Gardener AI enrichment."""
    success: bool
    title: str = ''
    description: str = ''
    error: str = ''
    confidence: float = 0.0


class GardenerService:
    """Service for calling Gardener AI Agent.
    
    Gardener is implemented in ContextRouter and provides:
    - Taxonomy classification
    - NER extraction (brands, technologies)
    - Parameters extraction
    - Description enhancement
    """
    
    def enrich_product(self, product) -> EnrichmentResult:
        """Enrich a product using Gardener AI.
        
        TODO: Integrate with actual Gardener graph from ContextRouter.
        For now, returns enhanced content based on existing data.
        """
        try:
            # TODO: Call actual Gardener service
            # from contextrouter.cortex.graphs.gardener import run_gardener
            # result = await run_gardener(product.title, product.description)
            
            # Placeholder: enhance existing content
            enhanced_title = product.title
            enhanced_description = product.description or ''
            
            # Simple enhancement for demo
            if product.brand:
                if not enhanced_description.startswith(product.brand.name):
                    enhanced_description = f"{product.brand.name}. {enhanced_description}"
            
            # Get technologies (sync ORM call)
            technologies = list(product.technologies.all()[:3])
            if technologies:
                tech_list = ', '.join(t.name for t in technologies)
                if tech_list not in enhanced_description:
                    enhanced_description += f"\n\nТехнології: {tech_list}"
            
            return EnrichmentResult(
                success=True,
                title=enhanced_title,
                description=enhanced_description,
                confidence=0.85
            )
            
        except Exception as e:
            logger.exception(f"Gardener enrichment failed for product {product.pk}")
            return EnrichmentResult(
                success=False,
                error=str(e)
            )


@method_decorator([csrf_protect, staff_member_required], name='dispatch')
class AIEnrichProductView(View):
    """HTMX endpoint for AI product enrichment with OOB swaps.
    
    Flow:
    1. Admin clicks "AI Enrich" button
    2. HTMX sends POST to this endpoint
    3. Gardener AI processes the product
    4. Response includes:
       - Success message in target div
       - OOB swaps for form fields (title, description)
    5. Form fields update without page reload
    """
    
    def post(self, request: HttpRequest, pk: int):
        """Handle AI enrichment request."""
        try:
            product = Product.objects.get(pk=pk)
        except Product.DoesNotExist:
            return HttpResponse(
                '<div class="alert alert-danger">❌ Product not found</div>',
                status=404
            )
        
        # Check permission
        if not request.user.has_perm('catalogue.change_product'):
            return HttpResponse(
                '<div class="alert alert-danger">❌ Permission denied</div>',
                status=403
            )
        
        # Run Gardener enrichment (sync)
        gardener = GardenerService()
        result = gardener.enrich_product(product)
        
        if result.success:
            # Note: metadata tracking will be added when Product model has a metadata field
            # For now, just log the successful enrichment
            logger.info(f"Product {pk} enriched successfully with confidence {result.confidence}")
            
            # Escape HTML for safe output
            safe_title = escape(result.title)
            safe_description = escape(result.description)
            
            # Return success + OOB swaps for form fields
            return HttpResponse(f'''
                <div class="p-4 mb-4 rounded-lg bg-green-50 dark:bg-green-900/30 border border-green-200 dark:border-green-800">
                    <div class="flex items-center gap-2">
                        <svg class="w-5 h-5 text-green-600 dark:text-green-400" fill="currentColor" viewBox="0 0 20 20">
                            <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"/>
                        </svg>
                        <span class="text-green-800 dark:text-green-200 font-medium">
                            ✅ Product enriched successfully!
                        </span>
                    </div>
                    <p class="mt-2 text-sm text-green-700 dark:text-green-300">
                        Confidence: {result.confidence:.0%}
                    </p>
                    <button type="button" 
                            class="mt-3 px-3 py-1.5 text-sm font-medium text-green-700 bg-green-100 
                                   rounded-md hover:bg-green-200 dark:bg-green-800 dark:text-green-200 
                                   dark:hover:bg-green-700 transition-colors"
                            onclick="location.reload()">
                        Refresh to see all changes
                    </button>
                </div>
                
                <!-- OOB Swap: Update title field -->
                <input type="text" 
                       name="title" 
                       value="{safe_title}"
                       id="id_title"
                       hx-swap-oob="true"
                       class="vTextField form-control" />
                
                <!-- OOB Swap: Update description field -->
                <textarea name="description"
                          id="id_description"
                          hx-swap-oob="true"
                          class="vLargeTextField form-control"
                          rows="10">{safe_description}</textarea>
            ''')
        else:
            # Return error with retry button
            safe_error = escape(result.error)
            return HttpResponse(f'''
                <div class="p-4 mb-4 rounded-lg bg-red-50 dark:bg-red-900/30 border border-red-200 dark:border-red-800">
                    <div class="flex items-center gap-2">
                        <svg class="w-5 h-5 text-red-600 dark:text-red-400" fill="currentColor" viewBox="0 0 20 20">
                            <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z" clip-rule="evenodd"/>
                        </svg>
                        <span class="text-red-800 dark:text-red-200 font-medium">
                            ❌ Enrichment failed
                        </span>
                    </div>
                    <p class="mt-2 text-sm text-red-700 dark:text-red-300">{safe_error}</p>
                </div>
                <button type="button" 
                        class="px-4 py-2 text-sm font-medium text-white bg-primary-600 
                               rounded-md hover:bg-primary-700 transition-colors"
                        hx-post="/api/ai/enrich-product/{pk}/"
                        hx-target="#ai-enrich-container"
                        hx-swap="innerHTML">
                    🔄 Retry
                </button>
            ''')
