"""AI Copilot Panel endpoints for Product admin sidebar.

Provides:
- GET /api/ai/product-panel/<pk>/ — enrichment status HTML fragment
- GET /api/ai/product-chat/<pk>/?action=... — SSE stream for quick actions
- POST /api/ai/product-chat/<pk>/ — chat message handler
"""

import json
import logging
import time

from django.conf import settings
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.views import View
from django.views.decorators.csrf import csrf_protect
from django.utils.decorators import method_decorator
from django.contrib.admin.views.decorators import staff_member_required
from django.utils.html import escape

from oscar.core.loading import get_model

logger = logging.getLogger(__name__)

Product = get_model('catalogue', 'Product')


@method_decorator(staff_member_required, name='dispatch')
class ProductAIPanelView(View):
    """Returns enrichment status HTML fragment for AI sidebar."""
    
    def get(self, request, pk):
        try:
            product = Product.objects.select_related('product_class', 'brand').get(pk=pk)
        except Product.DoesNotExist:
            return HttpResponse('<span style="color:red;">Product not found</span>', status=404)
        
        extra = product.extra_attrs or {}
        enriched = extra.get('ai_enriched', False)
        enriched_at = extra.get('ai_enriched_at', '')
        confidence = extra.get('ai_confidence', 0)
        
        # Build status HTML
        lines = []
        lines.append(f'<div style="font-weight:600;margin-bottom:4px;">Product #{pk}</div>')
        lines.append(f'<div style="color:#6b7280;font-size:12px;margin-bottom:8px;">{escape(product.title[:60])}</div>')
        
        if enriched:
            lines.append(
                f'<span class="badge-done">✅ Enriched ({confidence:.0%})</span>'
            )
            if enriched_at:
                lines.append(f'<div style="font-size:11px;color:#999;margin-top:2px;">Last: {enriched_at[:16]}</div>')
        else:
            lines.append('<span class="badge-pending">⏳ Not enriched</span>')
        
        # Show linked info
        brand_name = product.brand.name if product.brand else 'None'
        tech_count = product.technologies.count()
        dealer_count = product.dealer_products.count()
        
        lines.append('<div style="margin-top:8px;font-size:12px;">')
        lines.append(f'Brand: <strong>{escape(brand_name)}</strong><br>')
        lines.append(f'Technologies: <strong>{tech_count}</strong><br>')
        lines.append(f'Dealer Products: <strong>{dealer_count}</strong>')
        lines.append('</div>')
        
        return HttpResponse('\n'.join(lines))


@method_decorator(staff_member_required, name='dispatch')
class ProductAIChatView(View):
    """Handles AI chat and quick actions for product sidebar.
    
    GET with ?action= → SSE stream
    POST with JSON body → chat response
    """
    
    def get(self, request, pk):
        """SSE stream for quick actions."""
        action = request.GET.get('action', '')
        if not action:
            return JsonResponse({'error': 'No action specified'}, status=400)
        
        try:
            product = Product.objects.select_related('product_class', 'brand').get(pk=pk)
        except Product.DoesNotExist:
            return JsonResponse({'error': 'Product not found'}, status=404)
        
        return StreamingHttpResponse(
            self._stream_action(product, action, request.user),
            content_type='text/event-stream',
        )
    
    def post(self, request, pk):
        """Handle chat message."""
        try:
            product = Product.objects.select_related('product_class', 'brand').get(pk=pk)
        except Product.DoesNotExist:
            return JsonResponse({'error': 'Product not found'}, status=404)
        
        try:
            body = json.loads(request.body)
        except (json.JSONDecodeError, ValueError):
            return JsonResponse({'error': 'Invalid JSON'}, status=400)
        
        message = body.get('message', '').strip()
        if not message:
            return JsonResponse({'error': 'Empty message'}, status=400)
        
        # Process chat message
        response = self._handle_chat(product, message, request.user)
        return JsonResponse(response)
    
    def _stream_action(self, product, action, user):
        """Generator for SSE events."""
        handlers = {
            'enrich': self._action_enrich,
            'improve_description': self._action_improve_description,
            'generate_seo': self._action_generate_seo,
            'classify': self._action_classify,
            'translate': self._action_translate,
            'find_matches': self._action_find_matches,
        }
        
        handler = handlers.get(action)
        if not handler:
            yield f"event: error_msg\ndata: Unknown action: {action}\n\n"
            return
        
        try:
            for event in handler(product, user):
                yield event
        except Exception as e:
            logger.exception(f"AI action {action} failed for product {product.pk}")
            yield f"event: error_msg\ndata: {escape(str(e))}\n\n"
    
    def _action_enrich(self, product, user):
        """Full enrichment via Gardener service."""
        yield "event: token\ndata: Analyzing product...\n\n"
        
        from .ai_enrich import GardenerService
        gardener = GardenerService()
        result = gardener.enrich_product(product)
        
        if result.success:
            oob = {}
            if result.title and result.title != product.title:
                oob['title'] = result.title
            if result.description and result.description != (product.description or ''):
                oob['description'] = result.description
            
            yield f"event: token\ndata: ✅ Enrichment complete (confidence: {result.confidence:.0%})\n\n"
            
            done_data = json.dumps({'oob_updates': oob}) if oob else '{}'
            yield f"event: done\ndata: {done_data}\n\n"
        else:
            yield f"event: error_msg\ndata: {escape(result.error)}\n\n"
    
    def _action_improve_description(self, product, user):
        """Improve product description."""
        yield "event: token\ndata: Analyzing current description...\n\n"
        
        current = product.description or ''
        if not current:
            yield "event: token\ndata: \n\nNo description found. Generating from product title and attributes...\n\n"
        
        # TODO: Call actual LLM via ContextRouter
        # For now, provide placeholder
        improved = current
        if product.brand:
            brand_prefix = f"{product.brand.name}. "
            if not improved.startswith(brand_prefix):
                improved = brand_prefix + improved
        
        techs = list(product.technologies.all()[:5])
        if techs:
            tech_list = ', '.join(t.name for t in techs)
            if tech_list not in improved:
                improved += f"\n\nТехнології: {tech_list}"
        
        yield "event: token\ndata: \n\n📝 Description improved.\n\n"
        
        oob = {'description': improved} if improved != (product.description or '') else {}
        done_data = json.dumps({'oob_updates': oob})
        yield f"event: done\ndata: {done_data}\n\n"
    
    def _action_generate_seo(self, product, user):
        """Generate SEO meta tags."""
        yield "event: token\ndata: Generating SEO metadata...\n\n"
        
        # TODO: Call actual LLM
        title = product.title[:60] if product.title else ''
        desc = (product.description or product.title or '')[:155]
        
        yield f"event: token\ndata: \n\n🔍 SEO suggestions:\n• Title: {escape(title)}\n• Description: {escape(desc[:80])}...\n\n"
        
        oob = {
            'meta_title': title,
            'meta_description': desc,
        }
        done_data = json.dumps({'oob_updates': oob})
        yield f"event: done\ndata: {done_data}\n\n"
    
    def _action_classify(self, product, user):
        """Classify product category."""
        yield "event: token\ndata: Analyzing product for category classification...\n\n"
        
        # TODO: Call Gardener taxonomy classification
        categories = list(product.categories.all()[:3])
        if categories:
            cat_names = ', '.join(c.name for c in categories)
            yield f"event: token\ndata: \n\n📂 Current categories: {escape(cat_names)}\n\n"
        else:
            yield "event: token\ndata: \n\n📂 No categories assigned. Gardener classification needed.\n\n"
        
        yield "event: done\ndata: {}\n\n"
    
    def _action_translate(self, product, user):
        """Translate product content."""
        yield "event: token\ndata: Checking translations...\n\n"
        
        translations = product.translations or {}
        if translations.get('uk'):
            uk = translations['uk']
            fields = ', '.join(uk.keys())
            yield f"event: token\ndata: \n\n🌐 Ukrainian translations exist for: {fields}\n\n"
        else:
            yield "event: token\ndata: \n\n🌐 No Ukrainian translations yet. Use TranslationMixin to add.\n\n"
        
        yield "event: done\ndata: {}\n\n"
    
    def _action_find_matches(self, product, user):
        """Find dealer product matches."""
        yield "event: token\ndata: Searching for dealer product matches...\n\n"
        
        linked = product.dealer_products.select_related('dealer').all()[:10]
        if linked:
            yield f"event: token\ndata: \n\n🔗 {linked.count()} dealer products already linked:\n\n"
            for dp in linked:
                yield f"event: token\ndata: • {escape(dp.dealer.code)}: {escape(dp.sku or dp.name[:40])}\n\n"
        else:
            yield "event: token\ndata: \n\n🔗 No dealer products linked yet.\n\n"
            yield f"event: token\ndata: Go to <a href='/django-admin/harvester/dealerproduct/matching/'>Matching Dashboard</a> to link products.\n\n"
        
        yield "event: done\ndata: {}\n\n"
    
    def _handle_chat(self, product, message, user):
        """Process a free-form chat message about the product.
        
        TODO: Integrate with ContextRouter Mutator agent for real LLM responses.
        """
        msg_lower = message.lower()
        
        # Simple intent matching (placeholder until Mutator agent)
        if any(w in msg_lower for w in ['translate', 'переклад', 'перекласти']):
            return {
                'response': '🌐 Translation will be handled by the Mutator agent. '
                           'For now, use the 🇬🇧/📝 toggle in the form fields.',
            }
        
        if any(w in msg_lower for w in ['описати', 'describe', 'description', 'опис']):
            return {
                'response': f'📝 Current description has {len(product.description or "")} characters. '
                           'Use the "Improve Description" quick action to enhance it.',
            }
        
        if any(w in msg_lower for w in ['seo', 'мета', 'meta']):
            extra = product.extra_attrs or {}
            seo = extra.get('seo', {})
            return {
                'response': f'🔍 SEO status:\n'
                           f'• Meta title: {"✅" if seo.get("title") else "❌ Missing"}\n'
                           f'• Meta description: {"✅" if seo.get("description") else "❌ Missing"}\n'
                           'Use "Generate SEO" to auto-fill.',
            }
        
        # Default response
        return {
            'response': f'🤖 I understand your request about "{escape(message[:50])}". '
                       'This feature requires ContextRouter Mutator agent integration. '
                       'For now, try the quick actions above for common tasks.',
        }
