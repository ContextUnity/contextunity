#!/bin/bash
# Generate self-signed CA + service certificates for ContextUnity mTLS.
#
# Usage:
#   ./generate-certs.sh [cert_dir] [validity_days]
#
# Example:
#   ./generate-certs.sh ./certs 365
#
# Output:
#   cert_dir/
#   ├── ca.crt          # CA certificate (distribute to all services)
#   ├── ca.key          # CA private key (KEEP SECURE!)
#   ├── brain.crt       # Brain server certificate
#   ├── brain.key       # Brain server private key
#   ├── router.crt      # Router server certificate
#   ├── router.key      # Router server private key
#   ├── shield.crt      # Shield server certificate
#   ├── shield.key      # Shield server private key
#   ├── worker.crt      # Worker server certificate
#   ├── worker.key      # Worker server private key
#   ├── forge.crt       # Forge server certificate (consolidated view+workshop)
#   ├── forge.key       # Forge server private key
#   └── client.crt/key  # Generic client cert for projects (NSZU, etc.)
#
# After running, encrypt ca.key:
#   ansible-vault encrypt certs/ca.key
set -euo pipefail

CERT_DIR="${1:-./certs}"
VALIDITY_DAYS="${2:-365}"
CA_SUBJECT="/C=UA/ST=Kyiv/O=ContextUnity/CN=ContextUnity Internal CA"

echo "🔐 Generating ContextUnity TLS certificates"
echo "   Output:   $CERT_DIR"
echo "   Validity: $VALIDITY_DAYS days"
echo ""

mkdir -p "$CERT_DIR"

# ── 1. Generate CA ─────────────────────────────────────────────────

echo "📜 Generating CA..."
openssl genrsa -out "$CERT_DIR/ca.key" 4096 2>/dev/null
openssl req -x509 -new -nodes \
    -key "$CERT_DIR/ca.key" \
    -sha256 -days "$VALIDITY_DAYS" \
    -subj "$CA_SUBJECT" \
    -out "$CERT_DIR/ca.crt" 2>/dev/null
echo "   ✅ CA certificate generated"

# ── 2. Generate service certificates ──────────────────────────────

SERVICES=("brain" "router" "shield" "worker" "forge" "nszu" "client")

# Map services to their host IPs for SAN
declare -A SERVICE_IPS=(
    [brain]="192.168.77.123"
    [router]="192.168.77.124"
    [shield]="192.168.77.122"
    [worker]="192.168.77.125"
    [forge]="192.168.77.126"
    [nszu]="192.168.77.128"
    [client]=""
)
# NOTE: 'view' and 'workshop' retired -- consolidated into 'forge' (cu-forge on .126).
# Their previous certs/keys remain in the certs dir for any rollback path but are
# no longer issued by this script.

for SVC in "${SERVICES[@]}"; do
    echo "🔑 Generating $SVC certificate..."

    openssl genrsa -out "$CERT_DIR/$SVC.key" 2048 2>/dev/null

    # Build SAN IP list
    SAN_IPS="IP.1 = 127.0.0.1"
    if [[ -n "${SERVICE_IPS[$SVC]:-}" ]]; then
        SAN_IPS="${SAN_IPS}
IP.2 = ${SERVICE_IPS[$SVC]}"
    fi

    # Create CSR config with SANs
    cat > "$CERT_DIR/_$SVC.cnf" <<EOF
[req]
default_bits = 2048
prompt = no
distinguished_name = dn
req_extensions = v3_req

[dn]
C = UA
ST = Kyiv
O = ContextUnity
CN = context${SVC}

[v3_req]
subjectAltName = @alt_names
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth, clientAuth

[alt_names]
DNS.1 = ${SVC}
DNS.2 = context${SVC}
DNS.3 = localhost
DNS.4 = ${SVC}.contextunity.ts.net
${SAN_IPS}
EOF

    # Generate CSR
    openssl req -new \
        -key "$CERT_DIR/$SVC.key" \
        -config "$CERT_DIR/_$SVC.cnf" \
        -out "$CERT_DIR/_$SVC.csr" 2>/dev/null

    # Sign with CA
    openssl x509 -req \
        -in "$CERT_DIR/_$SVC.csr" \
        -CA "$CERT_DIR/ca.crt" \
        -CAkey "$CERT_DIR/ca.key" \
        -CAcreateserial \
        -days "$VALIDITY_DAYS" \
        -sha256 \
        -extensions v3_req \
        -extfile "$CERT_DIR/_$SVC.cnf" \
        -out "$CERT_DIR/$SVC.crt" 2>/dev/null

    # Cleanup temp files
    rm -f "$CERT_DIR/_$SVC.csr" "$CERT_DIR/_$SVC.cnf"

    echo "   ✅ $SVC.crt + $SVC.key"
done

# Cleanup CA serial
rm -f "$CERT_DIR/ca.srl"

# ── 3. Set permissions ────────────────────────────────────────────

chmod 600 "$CERT_DIR"/*.key
chmod 644 "$CERT_DIR"/*.crt

echo ""
echo "═══════════════════════════════════════════════════"
echo "✅ All certificates generated in $CERT_DIR"
echo ""
echo "⚠️  IMPORTANT: Encrypt the CA private key before committing:"
echo "   ansible-vault encrypt $CERT_DIR/ca.key"
echo ""
echo "📋 To enable TLS, add to .env:"
echo "   GRPC_TLS_ENABLED=true"
echo "   GRPC_TLS_CA_CERT=$CERT_DIR/ca.crt"
echo "   GRPC_TLS_SERVER_CERT=$CERT_DIR/<service>.crt"
echo "   GRPC_TLS_SERVER_KEY=$CERT_DIR/<service>.key"
echo "   GRPC_TLS_CLIENT_CERT=$CERT_DIR/client.crt"
echo "   GRPC_TLS_CLIENT_KEY=$CERT_DIR/client.key"
echo "═══════════════════════════════════════════════════"
