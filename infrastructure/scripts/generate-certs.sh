#!/bin/bash
# Generate self-signed CA + service, store and per-host client certificates for ContextUnity mTLS.
#
# Usage:
#   ./generate-certs.sh [cert_dir] [validity_days] [ansible_inventory]
#
# With an inventory, store SANs and client hosts come from it (needs ansible-inventory).
# Without one, stores are named cu-data / cu-infra and default client hosts are issued.
#
# Output:
#   cert_dir/
#   ├── ca.{crt,key}                      # CA (distribute ca.crt; KEEP ca.key SECURE!)
#   ├── {brain,router,shield,worker,forge}.{crt,key}  # Service server certificates
#   ├── {redis,postgres,temporal}.{crt,key}           # Store server certificates
#   ├── clients/<host>.{crt,key}          # Per-host client certificates
#   └── client.{crt,key}                  # Generic client cert for consumer projects
#
# After running, encrypt ca.key:
#   ansible-vault encrypt certs/ca.key
set -euo pipefail
umask 077

CERT_DIR="${1:-./certs}"
VALIDITY_DAYS="${2:-365}"
INVENTORY="${3:-}"

# "<kind> <host or address>" rows.
LAYOUT="client cu-brain
client cu-router
client cu-worker
client cu-shield
client cu-forge
client cu-infra
redis cu-infra
postgres cu-data
postgres 192.168.77.120
temporal cu-infra
temporal temporal"

# Resolve the inventory before writing anything, so a bad inventory leaves no partial PKI.
if [[ -n "$INVENTORY" ]]; then
    [[ -f "$INVENTORY" && -r "$INVENTORY" ]] || { echo "Inventory is not a readable file: $INVENTORY" >&2; exit 1; }
    LAYOUT=$(ansible-inventory -i "$INVENTORY" --list | python3 -I -c '
import ipaddress, json, re, sys
inventory = json.load(sys.stdin)
hosts = inventory["_meta"]["hostvars"]
def members(group):
    node = inventory.get(group, {})
    return node.get("hosts", []) + [name for child in node.get("children", []) for name in members(child)]
apps = list(dict.fromkeys(members("cu_app")))
rows = [("client", host) for host in apps]
stores = (("redis", "redis", "cu_redis_host", "cu-infra"), ("postgres", "postgresql", "cu_data_host", "cu-data"),
          ("temporal", "temporal", "cu_temporal_host", "temporal"))
for kind, service, reference, alias in stores:
    owners = [name for name, host in hosts.items() if service in host.get("cu_data_services", [])]
    if not owners:
        sys.exit(f"inventory has no {service} host")
    names = [host[reference] for host in hosts.values() if reference in host]
    names += [hosts[name].get("ansible_host", name) for name in owners]
    rows += [(kind, name) for name in [*names, alias]]
    if kind == "temporal":
        rows += [("client", name) for name in owners]
def usable(kind, value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]*", value):
        return False
    if kind == "client":
        return len(value) <= 64  # X.509 common name limit
    if ":" in value or re.fullmatch(r"[0-9.]+", value):
        try:
            ipaddress.ip_address(value)
        except ValueError:
            return False
    return True
invalid = [value for kind, value in rows if not usable(kind, str(value))]
if not apps or invalid:
    sys.exit(f"inventory needs cu_app hosts and literal host names or addresses; rejected: {invalid}")
print("\n".join(dict.fromkeys(f"{kind} {value}" for kind, value in rows)))
')
fi

# subjectAltName for one store kind; clients match an IP only against an IP SAN.
store_san() {
    local kind value san="DNS:localhost,IP:127.0.0.1"
    while read -r kind value; do
        [[ "$kind" == "$1" && "$value" != localhost && "$value" != 127.0.0.1 ]] || continue
        if [[ "$value" =~ ^[0-9.]+$ || "$value" == *:* ]]; then san+=",IP:$value"; else san+=",DNS:$value"; fi
    done <<<"$LAYOUT"
    echo "$san"
}

# issue <path without extension> <CN> <extendedKeyUsage> [subjectAltName]
issue() {
    openssl req -new -newkey rsa:2048 -nodes -keyout "$1.key" \
        -subj "/C=UA/ST=Kyiv/O=ContextUnity/CN=$2" -out "$1.csr" 2>/dev/null
    printf '%s\n' "basicConstraints=CA:FALSE" "keyUsage=digitalSignature,keyEncipherment" \
        "extendedKeyUsage=$3" "subjectKeyIdentifier=hash" "authorityKeyIdentifier=keyid" >"$1.ext"
    [[ -z "${4:-}" ]] || echo "subjectAltName=$4" >>"$1.ext"
    openssl x509 -req -in "$1.csr" -CA "$CERT_DIR/ca.crt" -CAkey "$CERT_DIR/ca.key" -CAcreateserial \
        -days "$VALIDITY_DAYS" -sha256 -extfile "$1.ext" -out "$1.crt" 2>/dev/null
    rm -f "$1.csr" "$1.ext"
    echo "   ✅ ${1#"$CERT_DIR"/}.crt + .key"
}

echo "🔐 Generating ContextUnity TLS certificates"
echo "   Output:   $CERT_DIR"
echo "   Validity: $VALIDITY_DAYS days"
echo ""

mkdir -p "$CERT_DIR/clients"
chmod 755 "$CERT_DIR" "$CERT_DIR/clients"

# ── 1. Generate CA ─────────────────────────────────────────────────

echo "📜 Generating CA..."
openssl genrsa -out "$CERT_DIR/ca.key" 4096 2>/dev/null
openssl req -x509 -new -key "$CERT_DIR/ca.key" -sha256 -days "$VALIDITY_DAYS" -out "$CERT_DIR/ca.crt" \
    -config <(printf '%s\n' "[req]" "prompt=no" "distinguished_name=dn" "x509_extensions=v3_ca" \
        "[dn]" "C=UA" "ST=Kyiv" "O=ContextUnity" "CN=ContextUnity Internal CA" \
        "[v3_ca]" "basicConstraints=critical,CA:TRUE" "keyUsage=critical,keyCertSign,cRLSign" \
        "subjectKeyIdentifier=hash")

# ── 2. Generate certificates ──────────────────────────────────────

# Map services to their host IPs for SAN
declare -A SERVICE_IPS=(
    [brain]="192.168.77.123"
    [router]="192.168.77.124"
    [shield]="192.168.77.122"
    [worker]="192.168.77.125"
    [forge]="192.168.77.126"
)
# NOTE: 'view' and 'workshop' retired -- consolidated into 'forge' (cu-forge on .126).
# Their previous certs/keys remain in the certs dir for any rollback path but are
# no longer issued by this script.

for SVC in brain router shield worker forge client; do
    SAN="DNS:$SVC,DNS:context$SVC,DNS:localhost,DNS:$SVC.contextunity.ts.net,IP:127.0.0.1"
    [[ -z "${SERVICE_IPS[$SVC]:-}" ]] || SAN+=",IP:${SERVICE_IPS[$SVC]}"
    issue "$CERT_DIR/$SVC" "context$SVC" "serverAuth,clientAuth" "$SAN"
done

issue "$CERT_DIR/redis" contextredis serverAuth "$(store_san redis)"
issue "$CERT_DIR/postgres" contextpostgres serverAuth "$(store_san postgres)"
# Temporal presents this certificate on both ends of its internode connections.
issue "$CERT_DIR/temporal" contexttemporal "serverAuth,clientAuth" "$(store_san temporal)"

while read -r kind host; do
    [[ "$kind" == client ]] || continue
    issue "$CERT_DIR/clients/$host" "$host" clientAuth
done <<<"$LAYOUT"

# Cleanup CA serial
rm -f "$CERT_DIR/ca.srl"

# ── 3. Set permissions ────────────────────────────────────────────

chmod 600 "$CERT_DIR"/*.key "$CERT_DIR"/clients/*.key
chmod 644 "$CERT_DIR"/*.crt "$CERT_DIR"/clients/*.crt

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
