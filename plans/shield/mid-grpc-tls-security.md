# gRPC TLS Security

**Status:** READY
**Complexity:** MID
**Estimate:** 4-6 годин

## Опис

Всі gRPC канали в екосистемі ContextUnity використовують `insecure_channel()`. Для production необхідно впровадити TLS encryption.

## Проблемні Місця

| Файл | Рядок | Код |
|------|-------|-----|
| `contextcore/sdk.py` | 202 | `grpc.aio.insecure_channel(self.host)` |
| `contextcore/sdk.py` | 252 | `grpc.insecure_channel(self.host)` |
| `contextbrain/service.py` | 143 | `server.add_insecure_port("[::]:50051")` |

## Рішення

### 1. Certificates Management

**Варіант A: Self-signed (dev/staging)**
```bash
# Генерація CA та сертифікатів
openssl genrsa -out ca.key 4096
openssl req -new -x509 -key ca.key -sha256 -subj "/CN=ContextUnity CA" -days 365 -out ca.crt

# Server cert
openssl genrsa -out server.key 4096
openssl req -new -key server.key -subj "/CN=contextbrain" -out server.csr
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -out server.crt -days 365
```

**Варіант B: cert-manager (Kubernetes)**
```yaml
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: brain-grpc-cert
spec:
  secretName: brain-grpc-tls
  issuerRef:
    name: letsencrypt-prod
    kind: ClusterIssuer
  dnsNames:
    - brain.contextunity.svc.cluster.local
```

### 2. Server-side Implementation (Brain)

```python
# contextbrain/service.py

import os

async def serve():
    server = grpc.aio.server()
    brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(), server)
    
    tls_enabled = os.getenv("GRPC_TLS_ENABLED", "false").lower() == "true"
    
    if tls_enabled:
        with open(os.getenv("GRPC_SERVER_CERT"), "rb") as f:
            server_cert = f.read()
        with open(os.getenv("GRPC_SERVER_KEY"), "rb") as f:
            server_key = f.read()
        with open(os.getenv("GRPC_CA_CERT"), "rb") as f:
            ca_cert = f.read()
        
        credentials = grpc.ssl_server_credentials(
            [(server_key, server_cert)],
            root_certificates=ca_cert,
            require_client_auth=True,  # mTLS
        )
        server.add_secure_port("[::]:50051", credentials)
        logger.info("Brain Service starting on :50051 (TLS)")
    else:
        server.add_insecure_port("[::]:50051")
        logger.warning("Brain Service starting on :50051 (INSECURE)")
    
    await server.start()
    await server.wait_for_termination()
```

### 3. Client-side Implementation (Core SDK)

```python
# contextcore/sdk.py

class BrainClient:
    def __init__(self, host: str | None = None, mode: str | None = None):
        self.mode = mode or os.getenv("CONTEXT_BRAIN_MODE", "grpc")
        self.host = host or os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
        self.tls_enabled = os.getenv("GRPC_TLS_ENABLED", "false").lower() == "true"
        
        if self.mode == "grpc":
            if self.tls_enabled:
                self.channel = self._create_secure_channel()
            else:
                self.channel = grpc.aio.insecure_channel(self.host)
            self._stub = brain_pb2_grpc.BrainServiceStub(self.channel)
    
    def _create_secure_channel(self):
        with open(os.getenv("GRPC_CLIENT_CERT"), "rb") as f:
            client_cert = f.read()
        with open(os.getenv("GRPC_CLIENT_KEY"), "rb") as f:
            client_key = f.read()
        with open(os.getenv("GRPC_CA_CERT"), "rb") as f:
            ca_cert = f.read()
        
        credentials = grpc.ssl_channel_credentials(
            root_certificates=ca_cert,
            private_key=client_key,
            certificate_chain=client_cert,
        )
        return grpc.aio.secure_channel(self.host, credentials)
```

### 4. Environment Variables

```bash
# .env.example additions
GRPC_TLS_ENABLED=true
GRPC_CA_CERT=/certs/ca.crt
GRPC_SERVER_CERT=/certs/server.crt
GRPC_SERVER_KEY=/certs/server.key
GRPC_CLIENT_CERT=/certs/client.crt
GRPC_CLIENT_KEY=/certs/client.key
```

## Тестування

1. Запустити Brain з TLS
2. Підключитися клієнтом з правильними сертифікатами → успіх
3. Підключитися без сертифікатів → `UNAVAILABLE: Handshake failed`
4. Підключитися з невірним CA → `UNAVAILABLE: Certificate verification failed`

## Checklist

- [ ] Оновити `contextbrain/service.py` — secure port
- [ ] Оновити `contextcore/sdk.py` — BrainClient TLS
- [ ] Оновити `contextcore/sdk.py` — WorkerClient TLS
- [ ] Додати env variables до `.env.example`
- [ ] Створити Kubernetes Secret для сертифікатів
- [ ] Оновити Helm charts / manifests
- [ ] Документація по генерації сертифікатів
