# Echo Framework Capabilities for ContextUnity Components

**Status:** READY  
**Priority:** Medium  
**Complexity:** Mid  
**Dependencies:** Go 1.21+, Echo v4+

## Overview

Цей документ описує можливості та переваги використання [Echo Framework](https://echo.labstack.com/) для різних компонентів ContextUnity екосистеми. Echo - це високопродуктивний, мінімалістичний Go web framework, який ідеально підходить для високонавантажених proxy-сервісів та API gateway.

## 1. ContextZero - Primary Use Case

### 1.1 High-Performance Privacy Proxy

**Проблема:** ContextZero потребує високопродуктивного proxy з мінімальною затримкою (<50ms overhead) для обробки всіх запитів до зовнішніх LLM провайдерів.

**Рішення з Echo:**

#### Optimized Router
- **Zero Dynamic Memory Allocation**: Echo роутер працює без динамічних алокацій пам'яті, що критично для високого навантаження
- **Intelligent Route Prioritization**: Автоматична оптимізація маршрутів для швидкої обробки
- **Path Parameters**: Ефективна обробка параметрів шляху для маршрутизації запитів

```go
// Example: ContextZero proxy routes
e.POST("/api/v1/anonymize", anonymizeHandler)
e.POST("/api/v1/restore", restoreHandler)
e.GET("/api/v1/persona/:id", getPersonaHandler)
e.POST("/api/v1/persona/inject", injectPersonaHandler)
```

#### Middleware Chain для Privacy Pipeline
- **PII Detection Middleware**: Автоматичне виявлення PII перед обробкою
- **Encryption Middleware**: Шифрування чутливих даних з ефемерними ключами
- **Persona Injection Middleware**: Ін'єкція персон у запити
- **Audit Logging Middleware**: Логування подій без збереження PII

```go
// Middleware chain example
e.Use(
    middleware.Logger(),
    middleware.Recover(),
    piiDetectionMiddleware(),
    encryptionMiddleware(),
    personaInjectionMiddleware(),
    auditLoggingMiddleware(),
)
```

#### HTTP/2 Support
- **Streaming Voice Data**: Підтримка streaming для real-time voice processing
- **Multiplexing**: Паралельна обробка кількох запитів через одне з'єднання
- **Server Push**: Можливість push-повідомлень для AG-UI updates

### 1.2 Automatic TLS

**Проблема:** Потрібна автоматична конфігурація TLS для безпечних з'єднань.

**Рішення з Echo:**
- **Let's Encrypt Integration**: Автоматичне отримання та оновлення сертифікатів
- **Zero Configuration**: Мінімальна конфігурація для production-ready TLS

```go
e.AutoTLSManager.HostPolicy = autocert.HostWhitelist("contextzero.dev")
e.AutoTLSManager.Cache = autocert.DirCache("/var/www/.cache")
```

### 1.3 Data Binding & Validation

**Проблема:** Потрібна валідація та біндинг даних для ContextUnit протоколу.

**Рішення з Echo:**
- **JSON/XML Binding**: Автоматичний біндинг ContextUnit payloads
- **Form Data Binding**: Підтримка form-data для file uploads
- **Custom Validators**: Валідація ContextUnit структури

```go
type ContextUnit struct {
    UnitID       string                 `json:"unit_id" validate:"required,uuid"`
    ParentUnitID *string                `json:"parent_unit_id" validate:"omitempty,uuid"`
    Modality     string                 `json:"modality" validate:"required,oneof=text audio spatial"`
    Payload      map[string]interface{} `json:"payload" validate:"required"`
    // ... інші поля
}

func anonymizeHandler(c echo.Context) error {
    var unit ContextUnit
    if err := c.Bind(&unit); err != nil {
        return echo.NewHTTPError(400, "Invalid ContextUnit")
    }
    // Обробка unit
}
```

## 2. WebSocket Gateway для ContextSpatial

### 2.1 Real-time Voice Streaming

**Проблема:** ContextSpatial потребує real-time WebSocket для streaming voice data з мінімальною затримкою.

**Рішення з Echo:**
- **Native WebSocket Support**: Нативна підтримка WebSocket без додаткових бібліотек
- **Upgrade Handler**: Автоматичне оновлення HTTP до WebSocket
- **Concurrent Connections**: Ефективна обробка тисяч одночасних з'єднань

```go
e.GET("/ws/voice", func(c echo.Context) error {
    ws, err := upgrader.Upgrade(c.Response(), c.Request(), nil)
    if err != nil {
        return err
    }
    defer ws.Close()
    
    // Real-time voice streaming
    for {
        // Read audio chunk
        mt, message, err := ws.ReadMessage()
        if err != nil {
            break
        }
        
        // Process with voice morphing
        morphed := voiceMorpher.Morph(message)
        
        // Send back
        err = ws.WriteMessage(mt, morphed)
        if err != nil {
            break
        }
    }
    return nil
})
```

### 2.2 AG-UI Real-time Updates

**Проблема:** AG-UI потребує real-time оновлень Knowledge Graph через WebSocket.

**Рішення з Echo:**
- **Broadcast Support**: Можливість broadcast оновлень до всіх підключених клієнтів
- **Room-based Messaging**: Групування клієнтів за rooms для таргетованих оновлень

```go
// Broadcast graph updates to all AG-UI clients
func broadcastGraphUpdate(update GraphUpdate) {
    hub.broadcast <- update
}
```

## 3. Edge API Gateway для ContextRouter

### 3.1 Load Balancing & Routing

**Проблема:** Якщо потрібен edge gateway перед FastAPI ContextRouter для балансування навантаження.

**Рішення з Echo:**
- **Reverse Proxy**: Легка реалізація reverse proxy до ContextRouter instances
- **Health Checks**: Автоматичні health checks для backend сервісів
- **Circuit Breaker**: Захист від каскадних відмов

```go
// Reverse proxy to ContextRouter
e.Any("/router/*", func(c echo.Context) error {
    target := selectHealthyBackend() // Load balancing logic
    proxy := httputil.NewSingleHostReverseProxy(target)
    proxy.ServeHTTP(c.Response(), c.Request())
    return nil
})
```

### 3.2 Rate Limiting & Throttling

**Проблема:** Потрібен контроль швидкості запитів до LLM провайдерів.

**Рішення з Echo:**
- **Custom Middleware**: Легка реалізація rate limiting middleware
- **Redis Integration**: Використання Redis для distributed rate limiting
- **Per-User Limits**: Індивідуальні ліміти для кожного користувача

```go
func rateLimitMiddleware() echo.MiddlewareFunc {
    return func(next echo.HandlerFunc) echo.HandlerFunc {
        return func(c echo.Context) error {
            userID := getUserID(c)
            if !rateLimiter.Allow(userID) {
                return echo.NewHTTPError(429, "Rate limit exceeded")
            }
            return next(c)
        }
    }
}
```

### 3.3 Authentication & Authorization

**Проблема:** Потрібна централізована аутентифікація для всіх сервісів.

**Рішення з Echo:**
- **JWT Middleware**: Вбудована підтримка JWT токенів
- **ContextToken Validation**: Валідація ContextToken для service-to-service комунікації
- **Role-based Access**: Контроль доступу на основі ролей

```go
e.Use(middleware.JWTWithConfig(middleware.JWTConfig{
    SigningKey: []byte("secret"),
    TokenLookup: "header:Authorization",
}))
```

## 4. Metrics & Observability Service

### 4.1 Telemetry Collection

**Проблема:** Потрібен легкий HTTP сервер для збору ContextUnit metrics з усіх сервісів.

**Рішення з Echo:**
- **Minimal Overhead**: Мінімальний overhead для збору метрик
- **High Throughput**: Обробка тисяч метрик на секунду
- **JSON Binding**: Легкий біндинг ContextUnit metrics

```go
// Metrics collection endpoint
e.POST("/metrics/contextunit", func(c echo.Context) error {
    var metrics ContextUnitMetrics
    if err := c.Bind(&metrics); err != nil {
        return err
    }
    
    // Store in time-series DB (Prometheus, InfluxDB, etc.)
    metricsStore.Record(metrics)
    return c.NoContent(204)
})
```

### 4.2 Health Check Endpoints

**Проблема:** Потрібні health check endpoints для всіх сервісів.

**Рішення з Echo:**
- **Lightweight Health Checks**: Швидкі health checks без overhead
- **Dependency Checks**: Перевірка стану залежностей (Redis, DB, etc.)

```go
e.GET("/health", func(c echo.Context) error {
    health := HealthStatus{
        Status: "healthy",
        Dependencies: checkDependencies(),
    }
    return c.JSON(200, health)
})
```

## 5. Integration Architecture

### 5.1 Service Communication

```
┌─────────────────┐
│   User Client   │
└────────┬────────┘
         │ HTTP/WebSocket
         ▼
┌─────────────────────────────────────┐
│   Echo Services (Go)                │
│  ┌───────────────────────────────┐  │
│  │ ContextZero (Privacy Proxy)  │  │
│  └───────────────┬───────────────┘  │
│  ┌───────────────▼───────────────┐  │
│  │ WebSocket Gateway (Spatial)   │  │
│  └───────────────┬───────────────┘  │
│  ┌───────────────▼───────────────┐  │
│  │ Edge API Gateway (Router)     │  │
│  └───────────────┬───────────────┘  │
└──────────────────┼──────────────────┘
                   │ gRPC/HTTP
                   ▼
┌─────────────────────────────────────┐
│   Python Services                    │
│  ┌───────────────────────────────┐  │
│  │ ContextRouter (FastAPI)       │  │
│  └───────────────────────────────┘  │
│  ┌───────────────────────────────┐  │
│  │ ContextCommerce (Django)      │  │
│  └───────────────────────────────┘  │
│  ┌───────────────────────────────┐  │
│  │ ContextBrain (gRPC)          │  │
│  └───────────────────────────────┘  │
└─────────────────────────────────────┘
```

### 5.2 Protocol Support

- **gRPC**: Через ContextCore protos для service-to-service комунікації
- **HTTP REST**: Для proxy forwarding та API endpoints
- **WebSocket**: Для real-time updates та voice streaming
- **HTTP/2**: Для streaming та multiplexing

## 6. Performance Characteristics

### 6.1 Benchmarks (Expected)

- **Throughput**: 50,000+ requests/second на одному ядрі
- **Latency**: <1ms overhead для proxy forwarding
- **Memory**: Мінімальне використання пам'яті завдяки zero-allocation router
- **Concurrent Connections**: 10,000+ одночасних WebSocket з'єднань

### 6.2 Comparison with Python Alternatives

| Feature | Echo (Go) | FastAPI (Python) | Django (Python) |
|---------|-----------|------------------|----------------|
| Proxy Latency | <1ms | ~5-10ms | ~20-50ms |
| Throughput | 50k+ req/s | 10-20k req/s | 2-5k req/s |
| Memory Usage | Low | Medium | High |
| WebSocket | Native | Native | Requires ASGI |
| HTTP/2 | Native | Native | Limited |

## 7. Implementation Priorities

### Priority 1: ContextZero Core Proxy ⭐⭐⭐
- **Status**: READY
- **Complexity**: High
- **Dependencies**: Go 1.21+, Echo v4+, PII detection library
- **Timeline**: 4-6 weeks

**Features:**
- Anonymization proxy with PII detection
- Ephemeral encryption key management
- Persona injection middleware
- Response restoration

### Priority 2: WebSocket Gateway ⭐⭐
- **Status**: READY
- **Complexity**: Mid
- **Dependencies**: Echo WebSocket support
- **Timeline**: 2-3 weeks

**Features:**
- Real-time voice streaming
- AG-UI graph updates
- Broadcast messaging

### Priority 3: Edge API Gateway ⭐
- **Status**: DEFERRED
- **Complexity**: Mid
- **Dependencies**: ContextRouter stability
- **Timeline**: TBD

**Features:**
- Load balancing
- Rate limiting
- Authentication/Authorization

### Priority 4: Metrics Service ⭐
- **Status**: DEFERRED
- **Complexity**: Low
- **Dependencies**: Time-series DB setup
- **Timeline**: TBD

**Features:**
- ContextUnit metrics collection
- Health check endpoints
- Observability integration

## 8. Code Examples

### 8.1 Basic ContextZero Proxy Setup

```go
package main

import (
    "github.com/labstack/echo/v4"
    "github.com/labstack/echo/v4/middleware"
    "contextzero/proxy"
    "contextzero/anonymization"
    "contextzero/persona"
)

func main() {
    e := echo.New()
    
    // Middleware
    e.Use(middleware.Logger())
    e.Use(middleware.Recover())
    e.Use(middleware.CORS())
    
    // Privacy middleware
    e.Use(anonymization.PIIDetectionMiddleware())
    e.Use(anonymization.EncryptionMiddleware())
    e.Use(persona.InjectionMiddleware())
    
    // Routes
    e.POST("/api/v1/anonymize", proxy.AnonymizeHandler)
    e.POST("/api/v1/restore", proxy.RestoreHandler)
    e.GET("/api/v1/persona/:id", persona.GetHandler)
    e.POST("/api/v1/persona/inject", persona.InjectHandler)
    
    // Health check
    e.GET("/health", healthCheckHandler)
    
    // Start server
    e.Logger.Fatal(e.Start(":8080"))
}
```

### 8.2 WebSocket Voice Streaming

```go
func voiceStreamHandler(c echo.Context) error {
    ws, err := upgrader.Upgrade(c.Response(), c.Request(), nil)
    if err != nil {
        return err
    }
    defer ws.Close()
    
    // Get voice profile from query params
    profile := c.QueryParam("profile")
    morpher := voice.NewMorpher(profile)
    
    for {
        // Read audio chunk
        mt, message, err := ws.ReadMessage()
        if err != nil {
            break
        }
        
        // Apply voice morphing
        morphed, err := morpher.Morph(message)
        if err != nil {
            log.Error("Voice morphing failed", err)
            continue
        }
        
        // Send morphed audio back
        if err := ws.WriteMessage(mt, morphed); err != nil {
            break
        }
    }
    
    return nil
}
```

### 8.3 Rate Limiting Middleware

```go
func rateLimitMiddleware(limiter *rate.Limiter) echo.MiddlewareFunc {
    return func(next echo.HandlerFunc) echo.HandlerFunc {
        return func(c echo.Context) error {
            userID := getUserID(c)
            
            if !limiter.Allow(userID) {
                return c.JSON(429, map[string]string{
                    "error": "Rate limit exceeded",
                })
            }
            
            return next(c)
        }
    }
}
```

## 9. Testing Strategy

### 9.1 Unit Tests
- Middleware testing
- Handler testing
- Utility function testing

### 9.2 Integration Tests
- End-to-end proxy flow
- WebSocket connection handling
- Error scenarios

### 9.3 Performance Tests
- Load testing (wrk, k6)
- Latency benchmarking
- Memory profiling

## 10. Deployment Considerations

### 10.1 Containerization
- Multi-stage Docker builds
- Minimal base images (alpine)
- Health check probes

### 10.2 Monitoring
- Prometheus metrics export
- OpenTelemetry integration
- Structured logging

### 10.3 Scaling
- Horizontal scaling ready
- Stateless design
- Session management via Redis

## 11. Dependencies

### Required
- Go 1.21+
- Echo v4+
- Redis (for rate limiting, session storage)
- PII detection library (Presidio WASM or similar)

### Optional
- Prometheus client (for metrics)
- OpenTelemetry SDK (for tracing)
- Let's Encrypt client (for AutoTLS)

## 12. Risks & Mitigations

### Risk 1: Go Learning Curve
- **Mitigation**: Start with ContextZero as isolated service, gradual adoption

### Risk 2: Integration Complexity
- **Mitigation**: Use gRPC for service communication, maintain Python services

### Risk 3: Maintenance Overhead
- **Mitigation**: Keep Go services minimal, focus on proxy/gateway use cases

## 13. Success Metrics

- **Latency**: <50ms proxy overhead (target: <10ms)
- **Throughput**: 10,000+ requests/second per instance
- **Uptime**: 99.9% availability
- **Error Rate**: <0.1% failed requests

## 14. Next Steps

1. ✅ Analyze Echo framework capabilities (this document)
2. ⏳ Create detailed ContextZero proxy architecture plan
3. ⏳ Design WebSocket gateway specification
4. ⏳ Set up Go development environment
5. ⏳ Implement ContextZero MVP
6. ⏳ Performance testing and optimization

## References

- [Echo Framework Documentation](https://echo.labstack.com/)
- [Echo GitHub Repository](https://github.com/labstack/echo)
- ContextZero README: `/contextzero/README.md`
- ContextUnity Architecture: `/plans/ContextUnity.md`

---

**Last Updated:** 2026-01-XX  
**Author:** ContextUnity Team  
**Review Status:** Pending
