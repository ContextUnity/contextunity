#!/usr/bin/env bash
# Deploy ContextUnity services to target hosts with Ansible
#
# Usage:
#   ./deploy.sh                          # Full deploy (site.yml)
#   ./deploy.sh --tags app               # Only app services
#   ./deploy.sh --tags data              # Only data services
#   ./deploy.sh --limit cu-services      # Specific host
#   PLAYBOOK=deploy.yml ./deploy.sh      # Fast code-only deploy
#   PLAYBOOK=status.yml ./deploy.sh      # Check status
#   ./deploy.sh canonical-document-cutover # One-shot W3 hard cutover
#
# CellEdge cutover: read ../deployment.md#offline-celledge-cutover before a
# Stage migration. Deploy/restart does not migrate CellEdges; run the one-shot
# migration on cu-brain with the documented backup and systemd credential.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANSIBLE_DIR="$SCRIPT_DIR/../ansible"

PLAYBOOK="${PLAYBOOK:-site.yml}"
EXTRA_ARGS=("$@")

if [[ "${1:-}" == "canonical-document-cutover" ]]; then
    if [[ -n "${ANSIBLE_LIMIT:-}" ]]; then
        echo "canonical document cutover rejects partial host limits" >&2
        exit 2
    fi
    for arg in "${@:2}"; do
        if [[ "$arg" == "-l" || "$arg" == -l?* || "$arg" == "--limit" || "$arg" == --limit=* ]]; then
            echo "canonical document cutover rejects partial host limits" >&2
            exit 2
        fi
    done
    PLAYBOOK="canonical_document_cutover.yml"
    EXTRA_ARGS=("-e" "cu_canonical_document_cutover=true" "${@:2}")
fi

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
RED='\033[0;31m'
NC='\033[0m'

# Check prerequisites
if ! command -v ansible-playbook &>/dev/null; then
    echo -e "${RED}❌ ansible-playbook not found.${NC}"
    echo "   Install: pip install ansible"
    echo "   Or: pipx install ansible"
    exit 1
fi

# Check inventory
if [ ! -f "$ANSIBLE_DIR/inventory/hosts.yml" ]; then
    echo -e "${RED}❌ Inventory not found at $ANSIBLE_DIR/inventory/hosts.yml${NC}"
    echo "   Options:"
    echo "   1. Run Pulumi: ./provision.sh  (auto-generates inventory)"
    echo "   2. Create manually: cp inventory/hosts.yml.example inventory/hosts.yml"
    exit 1
fi

echo -e "${BLUE}🚀 Deploying ContextUnity...${NC}"
echo "   Playbook: $PLAYBOOK"
echo "   Extra args: ${EXTRA_ARGS[*]:-none}"
echo ""

cd "$ANSIBLE_DIR"
ansible-playbook \
    -i inventory/hosts.yml \
    "playbooks/$PLAYBOOK" \
    "${EXTRA_ARGS[@]}"

echo ""
echo -e "${GREEN}✅ Deployment complete!${NC}"
