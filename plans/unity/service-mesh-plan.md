# ContextUnity Service Mesh Plan

> Created: 2026-02-16
> Status: Draft

## Проблема

Зараз кожен сервіс дізнається про інші через **хардкод env vars**:

```
# cu-router .env
CONTEXT_BRAIN_URL=192.168.77.123:50051
CONTEXTSHIELD_GRPC_HOST=192.168.77.122:50054
CONTEXTZERO_GRPC_HOST=192.168.77.127:50053  ← забули додати → PII зламаний
```

**Наслідки:**
- Додаєш сервіс → оновлюєш env усіх залежних → перезапускаєш
- Забув env → сервіс мовчки деградує (як PII masking → `No module named 'contextzero'`)
- IP змінилось → ручна правка inventory + redeploy
- Немає health checks — сервіс может впасти, а залежні не знатимуть
- Масштабування (2 інстанси Brain) — неможливе без load balancer

## Поточна топологія

```
[cu-data]  192.168.77.120    PostgreSQL 16
[cu-infra] 192.168.77.121    Redis + Temporal
[cu-shield] 192.168.77.122   ContextShield (gRPC :50054)
[cu-brain] 192.168.77.123    ContextBrain  (gRPC :50051)
[cu-router] 192.168.77.124   ContextRouter (gRPC :50050)
[cu-worker] 192.168.77.125   ContextWorker (gRPC :50052)
[cu-view]  192.168.77.126    ContextView   (HTTP :8300)
[cu-zero]  192.168.77.127    ContextZero   (gRPC :50053) + Workshop (HTTP :8302)
```

7 LXC контейнерів, 8 сервісів, усі на одному Proxmox хості. gRPC між сервісами.

---

## Оцінка варіантів

### ❌ Redis-based Registry
```python
redis.hset("cu:services", "brain", "192.168.77.123:50051")
```
- **Плюси**: вже є Redis, простий код
- **Мінуси**: SPOF (Redis впав → все сліпе), нестандартний, немає health checks, немає DNS — gRPC не може використовувати native name resolution
- **Вердикт**: антипатерн для service discovery

### ⭐ Option A: Consul (HashiCorp)
**Зрілий, production-grade service discovery.**

- Service registration + health checks (gRPC/HTTP/TCP)
- DNS інтерфейс: `brain.service.consul:50051` — працює з gRPC `dns:///` resolver
- KV store для shared config
- UI (опціонально)
- Ansible roles є офіційні
- **Server mode** на cu-infra, **agent mode** на кожному LXC

```yaml
# consul service definition
service:
  name: brain
  port: 50051
  check:
    grpc: "localhost:50051"
    interval: "10s"
    timeout: "3s"
```

```python
# gRPC client connection (TLS via ContextShield certs)
creds = grpc.ssl_channel_credentials(root_certificates=ca_cert)
channel = grpc.secure_channel("dns:///brain.service.consul:50051", creds)
```

- **Плюси**: стандарт індустрії, gRPC-native health checks, DNS interface, proven на масштабах
- **Мінуси**: ще один сервіс для підтримки, Java-like complexity для 8 сервісів
- **Вердикт**: правильне рішення якщо плануємо рости

### ⭐ Option B: Tailscale + MagicDNS
**Zero-config mesh VPN з auto-DNS.**

- Кожен LXC отримує Tailscale identity → `cu-brain.tailnet-xxxx.ts.net`
- MagicDNS — автоматичне DNS для всіх машин у tailnet
- ACLs для security (cu-router може бачити cu-brain, але не cu-data)
- Працює across networks (якщо буде multi-site)
- WireGuard encryption із коробки

```python
# gRPC — просто DNS ім'я (TLS обов'язковий)
creds = grpc.ssl_channel_credentials(root_certificates=ca_cert)
channel = grpc.secure_channel("cu-brain:50051", creds)

# Або через Tailscale FQDN (Tailscale додає WireGuard encryption)
channel = grpc.secure_channel("cu-brain.tailnet-xxxx.ts.net:50051", creds)
```

- **Плюси**: zero infra overhead, encryption by default, multi-site ready, MagicDNS just works
- **Мінуси**: зовнішня залежність (Tailscale Inc), no health checks (тільки connectivity), $6/user для більше 3 users (free tier: 3 users, 100 devices)
- **Вердикт**: найпростіший шлях для малої команди

### ⭐ Option C: DNS-SD (Local DNS + gRPC native resolver)
**Lightweight DNS-based service discovery.**

CoreDNS або dnsmasq на cu-infra з SRV records:

```
# /etc/dnsmasq.d/contextunity.conf
address=/brain.cu.local/192.168.77.123
srv-host=_grpc._tcp.brain.cu.local,cu-brain.cu.local,50051
address=/router.cu.local/192.168.77.124
srv-host=_grpc._tcp.router.cu.local,cu-router.cu.local,50050
# ... etc
```

```python
# gRPC native DNS resolver (TLS via SharedConfig)
from contextcore import get_grpc_channel_credentials
creds = get_grpc_channel_credentials()
channel = grpc.secure_channel("dns:///brain.cu.local:50051", creds)
```

Health checks через простий cron скрипт (grpc_health_probe) що оновлює DNS.

- **Плюси**: zero dependencies, gRPC native, стандартний механізм, дуже легковагий
- **Мінуси**: ручне управління DNS записами (або Ansible), no built-in health checks, не масштабується до десятків сервісів
- **Вердикт**: best fit для нашого масштабу (8 сервісів)

### Option D: Envoy Sidecar / Linkerd
- **Вердикт**: overkill для LXC без Kubernetes

---

## Рекомендація: Гібрид C+A (DNS-SD зараз → Consul пізніше)

### Phase 1: DNS-SD (1-2 дні) — негайний фікс

**Мета**: всі сервіси знаходять одне одного через DNS, замість hardcoded IPs.

#### 1.1 CoreDNS на cu-infra

```yaml
# Ansible role: dns
# Install CoreDNS on cu-infra (192.168.77.121)

# Corefile
cu.local:53 {
    file /etc/coredns/cu.local.zone
    reload 10s
    log
    health :8053
}

. {
    forward . /etc/resolv.conf
}
```

```dns
; cu.local.zone — auto generated by Ansible
$ORIGIN cu.local.
@       IN SOA  ns.cu.local. admin.cu.local. 2026021601 3600 300 604800 60

; Service A records
brain       IN A    192.168.77.123
router      IN A    192.168.77.124
shield      IN A    192.168.77.122
zero        IN A    192.168.77.127
worker      IN A    192.168.77.125
view        IN A    192.168.77.126
data        IN A    192.168.77.120
infra       IN A    192.168.77.121

; SRV records (gRPC services)
_grpc._tcp.brain    IN SRV 10 100 50051 brain.cu.local.
_grpc._tcp.router   IN SRV 10 100 50050 router.cu.local.
_grpc._tcp.shield   IN SRV 10 100 50054 shield.cu.local.
_grpc._tcp.zero     IN SRV 10 100 50053 zero.cu.local.
_grpc._tcp.worker   IN SRV 10 100 50052 worker.cu.local.

; HTTP services
_http._tcp.view     IN SRV 10 100 8300  view.cu.local.
_http._tcp.workshop IN SRV 10 100 8302  zero.cu.local.
```

#### 1.2 Configure resolv.conf on all LXCs

```yaml
# Ansible task: all LXCs point to cu-infra as DNS
- name: Add cu.local DNS
  lineinfile:
    path: /etc/resolv.conf
    line: "nameserver 192.168.77.121"
    insertbefore: BOF
```

#### 1.3 ContextCore ServiceLocator

```python
# contextcore/sdk/service_locator.py
"""Lightweight service locator using DNS-SD."""
import socket
from functools import lru_cache

# Well-known service ports (fallback if SRV lookup fails)
_DEFAULT_PORTS = {
    "brain": 50051,
    "router": 50050,
    "shield": 50054,
    "zero": 50053,
    "worker": 50052,
    "view": 8300,
    "workshop": 8302,
}

# Env override pattern (backwards compat)
_ENV_OVERRIDES = {
    "brain": "CONTEXT_BRAIN_URL",
    "router": "CONTEXTROUTER_URL",
    "shield": "CONTEXTSHIELD_GRPC_HOST",
    "zero": "CONTEXTZERO_GRPC_HOST",
    "worker": "CONTEXT_WORKER_URL",
}


@lru_cache(maxsize=16)
def locate(service: str) -> str:
    """Resolve service endpoint: env override → DNS-SD → fallback.
    
    Returns: "host:port" string ready for gRPC channel.
    
    Usage:
        from contextcore.sdk import locate
        creds = grpc.ssl_channel_credentials(root_certificates=ca_cert)
        channel = grpc.secure_channel(locate("brain"), creds)
    """
    import os
    
    # 1. Env override (backwards compat)
    env_key = _ENV_OVERRIDES.get(service)
    if env_key:
        val = os.environ.get(env_key)
        if val:
            return val
    
    # 2. DNS-SD: try SRV record first
    try:
        answers = socket.getaddrinfo(
            f"{service}.cu.local", 
            None, 
            socket.AF_INET, 
            socket.SOCK_STREAM,
        )
        if answers:
            ip = answers[0][4][0]
            port = _DEFAULT_PORTS.get(service, 50051)
            return f"{ip}:{port}"
    except socket.gaierror:
        pass
    
    # 3. Fallback: hardcoded
    port = _DEFAULT_PORTS.get(service, 50051)
    return f"localhost:{port}"
```

#### 1.4 Adopt in services

```python
# BEFORE (hardcoded, fragile)
from contextrouter.core import get_core_config
host = get_core_config().router.contextzero_grpc_host

# AFTER (DNS-based, auto-discovery)
from contextcore.sdk import locate
host = locate("zero")
```

#### 1.5 Env templates cleanup

```jinja2
# router.env.j2 — BEFORE
CONTEXT_BRAIN_URL=192.168.77.123:50051
CONTEXTSHIELD_GRPC_HOST=192.168.77.122:50054
CONTEXTZERO_GRPC_HOST=192.168.77.127:50053

# router.env.j2 — AFTER
# Service discovery via DNS (cu.local)
# Only override if NOT using DNS:
# CONTEXT_BRAIN_URL=brain.cu.local:50051
```

### Phase 2: gRPC Health Checks (1 день)

```python
# contextcore/sdk/health.py
"""gRPC health check server (standard grpc.health.v1)."""

from grpc_health.v1 import health, health_pb2, health_pb2_grpc

def add_health_check(server: grpc.Server):
    """Add standard gRPC health service to a server."""
    health_servicer = health.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)
    health_servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    return health_servicer
```

CoreDNS health check plugin:
```
cu.local:53 {
    file /etc/coredns/cu.local.zone
    health_check {
        grpc brain.cu.local:50051 interval 10s
        grpc router.cu.local:50050 interval 10s
        # unhealthy → remove A record
    }
}
```

### Phase 3: Consul Migration (якщо потрібно масштабування)

Промінити CoreDNS → Consul DNS interface. Сервіси реєструються автоматично:

```python
# contextcore/sdk/service_locator.py — consul mode
def locate(service: str) -> str:
    # DNS fallback chain: consul → coredns → env → hardcoded
    try:
        return _resolve_dns(f"{service}.service.consul")
    except:
        return _resolve_dns(f"{service}.cu.local")
```

Сервіси не треба міняти — `locate("brain")` працює однаково.

---

## Зведена таблиця

| Аспект | Зараз (env) | Phase 1 (DNS-SD) | Phase 2 (+health) | Phase 3 (Consul) |
|--------|-------------|-------------------|--------------------|--------------------|
| Discovery | ❌ Hardcoded | ✅ DNS auto | ✅ DNS auto | ✅ Service catalog |
| Health | ❌ Немає | ❌ Немає | ✅ gRPC probe | ✅ Native |
| Failover | ❌ Manual | ❌ Manual | ⚠️ Remove record | ✅ Auto |
| Multi-instance | ❌ Неможливо | ⚠️ Round-robin A | ⚠️ Round-robin | ✅ Load balancing |
| UI | ❌ Немає | ❌ Немає | ❌ Немає | ✅ Consul UI |
| Інфра overhead | 0 | CoreDNS binary | +grpc_health_probe | Consul cluster |
| Зусилля | — | 1-2 дні | 0.5 дня | 2-3 дні |

## Файли для Phase 1

```
infrastructure/
├── ansible/
│   ├── roles/
│   │   └── dns/                          ← NEW 
│   │       ├── tasks/main.yml
│   │       ├── templates/
│   │       │   ├── Corefile.j2
│   │       │   └── cu.local.zone.j2      ← auto-generated from inventory
│   │       └── handlers/main.yml
│   ├── playbooks/
│   │   └── dns.yml                       ← NEW
│
services/contextcore/
├── src/contextcore/sdk/
│   ├── service_locator.py                ← NEW
│   └── health.py                         ← NEW (Phase 2)
```

## Не робити

- ❌ Redis service registry — SPOF, нестандартний
- ❌ Envoy/Linkerd sidecar — overkill для LXC
- ❌ etcd кластер — overkill для 8 сервісів
- ❌ mDNS/Avahi — ненадійний в LXC containers
- ❌ Tailscale — зовнішня залежність, платний для команди, ускладнює debugging

## Рішення на сьогодні

Поки Phase 1 не реалізована, **env vars залишаються**. Додано:
- `CONTEXTZERO_GRPC_HOST` в router.env.j2
- `cu_zero_host` в hosts.yml для cu-router

Це працює зараз. DNS-SD — наступний крок.
