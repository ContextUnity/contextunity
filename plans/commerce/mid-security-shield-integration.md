# Security: Shield Integration та Django Hardening

**Status:** READY
**Complexity:** MID
**Estimate:** 3-5 годин

## Опис

Інтегрувати ContextShield для захисту ContextCommerce та виправити небезпечні Django налаштування.

## Проблеми

### 1. ALLOWED_HOSTS Wildcard
**Файл:** `config/settings.py`, рядок 30
```python
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["*"])  # НЕБЕЗПЕЧНО
```

### 2. Shield Не Підключений
ContextShield має перевіряти:
- Prompt Injection у Chat Copilot
- PII у вхідних даних
- Audit logging

## Рішення

### Частина 1: Django Hardening

```python
# config/settings.py

# 1. Видалити wildcard з ALLOWED_HOSTS
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

# 2. Додати security middleware
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # ... existing ...
]

# 3. Security Headers
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# 4. CSRF Protection
CSRF_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_HTTPONLY = True

# 5. Session Security
SESSION_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

# 6. HTTPS в production
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
```

### Частина 2: Shield Integration

#### 2.1 Додати Shield Middleware

```python
# src/core/middleware/shield.py

import httpx
from django.conf import settings
from django.http import JsonResponse

class ShieldMiddleware:
    """
    Middleware that sends requests through ContextShield for validation.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
        self.shield_url = settings.CONTEXT_SHIELD_URL
        self.enabled = settings.CONTEXT_SHIELD_ENABLED
    
    def __call__(self, request):
        if not self.enabled:
            return self.get_response(request)
        
        # Only check POST/PUT/PATCH with body
        if request.method in ("POST", "PUT", "PATCH") and request.body:
            verdict = self._check_with_shield(request)
            if not verdict.get("allowed", False):
                return JsonResponse(
                    {"error": "Request blocked by security policy", 
                     "reason": verdict.get("reason")},
                    status=403
                )
        
        return self.get_response(request)
    
    def _check_with_shield(self, request) -> dict:
        try:
            response = httpx.post(
                f"{self.shield_url}/validate",
                json={
                    "content": request.body.decode("utf-8", errors="replace"),
                    "endpoint": request.path,
                    "method": request.method,
                },
                timeout=1.0,  # Не блокувати надовго
            )
            return response.json()
        except Exception:
            # Fail open — якщо Shield недоступний, пропускаємо
            return {"allowed": True, "reason": "shield_unavailable"}
```

#### 2.2 Інтегрувати в Chat Copilot

```python
# src/editor_ui/views.py

from contextcore import ContextShield

async def copilot_chat(request):
    user_message = request.POST.get("message", "")
    
    # Shield validation для потенційного prompt injection
    shield = ContextShield()
    validation = await shield.validate_prompt(user_message)
    
    if validation.has_injection:
        return JsonResponse({
            "error": "Suspicious content detected",
            "blocked_patterns": validation.patterns
        }, status=400)
    
    # Proceed with LLM call...
```

#### 2.3 Settings

```python
# config/settings.py additions

# =====================================================
# ContextShield Configuration
# =====================================================
CONTEXT_SHIELD_ENABLED = env.bool("CONTEXT_SHIELD_ENABLED", default=True)
CONTEXT_SHIELD_URL = env("CONTEXT_SHIELD_URL", default="http://localhost:8082")

# Add to MIDDLEWARE
MIDDLEWARE = [
    # ... existing ...
    "src.core.middleware.shield.ShieldMiddleware",
]
```

### Частина 3: Audit Logging

```python
# src/core/middleware/audit.py

import json
import logging
from django.utils import timezone

audit_logger = logging.getLogger("audit")

class AuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        response = self.get_response(request)
        
        # Log mutations
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            audit_logger.info(json.dumps({
                "timestamp": timezone.now().isoformat(),
                "user": str(request.user) if request.user.is_authenticated else "anonymous",
                "method": request.method,
                "path": request.path,
                "status": response.status_code,
                "ip": self._get_client_ip(request),
            }))
        
        return response
    
    def _get_client_ip(self, request):
        x_forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
        if x_forwarded:
            return x_forwarded.split(",")[0].strip()
        return request.META.get("REMOTE_ADDR")
```

## Environment Variables

```bash
# .env.example additions
ALLOWED_HOSTS=commerce.example.com,localhost
CONTEXT_SHIELD_ENABLED=true
CONTEXT_SHIELD_URL=http://shield:8082
```

## Тестування

1. Запустити без ALLOWED_HOSTS → помилка 400
2. POST з prompt injection → 403 від Shield
3. Перевірити audit logs у `/var/log/commerce/audit.log`

## Checklist

- [ ] Видалити `*` з ALLOWED_HOSTS default
- [ ] Додати security headers
- [ ] Створити `ShieldMiddleware`
- [ ] Інтегрувати в settings.py
- [ ] Додати Audit logging
- [ ] Оновити `.env.example`
- [ ] Тестування
- [ ] Документація
