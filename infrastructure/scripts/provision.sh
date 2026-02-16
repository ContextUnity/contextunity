#!/usr/bin/env bash
# Provision ContextUnity infrastructure on Proxmox 9
#
# Usage:
#   ./provision.sh              # Create/update containers (pulumi up)
#   ./provision.sh preview      # Preview changes
#   ./provision.sh destroy      # Destroy all containers
#   ./provision.sh output       # Show stack outputs
#   ./provision.sh ssh <host>   # SSH into a container
#
# Prerequisites:
#   - Pulumi CLI installed
#   - PROXMOX_VE_ENDPOINT, PROXMOX_VE_USERNAME/PASSWORD or PROXMOX_VE_API_TOKEN set
#   - Pulumi.dev.yaml configured (copy from Pulumi.dev.yaml.example)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PULUMI_DIR="$SCRIPT_DIR/../pulumi"
ACTION="${1:-up}"

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

# Check prerequisites
check_prereqs() {
    if ! command -v pulumi &>/dev/null; then
        echo -e "${RED}❌ Pulumi CLI not found.${NC}"
        echo "   Install: curl -fsSL https://get.pulumi.com | sh"
        exit 1
    fi

    if [ -z "${PROXMOX_VE_ENDPOINT:-}" ]; then
        echo -e "${YELLOW}⚠️  PROXMOX_VE_ENDPOINT not set.${NC}"
        echo "   export PROXMOX_VE_ENDPOINT=\"https://your-proxmox:8006\""
        echo "   export PROXMOX_VE_USERNAME=\"root@pam\""
        echo "   export PROXMOX_VE_PASSWORD=\"...\""
        exit 1
    fi

    if [ ! -f "$PULUMI_DIR/Pulumi.dev.yaml" ]; then
        echo -e "${YELLOW}⚠️  Stack config not found.${NC}"
        echo "   cp $PULUMI_DIR/Pulumi.dev.yaml.example $PULUMI_DIR/Pulumi.dev.yaml"
        echo "   # Then edit with your values"
        exit 1
    fi
}

case "$ACTION" in
    up)
        check_prereqs
        echo -e "${BLUE}🚀 Provisioning ContextUnity infrastructure...${NC}"
        cd "$PULUMI_DIR"
        uv sync --quiet 2>/dev/null || true
        pulumi up --yes --stack dev
        echo ""
        echo -e "${GREEN}✅ Infrastructure provisioned!${NC}"
        echo ""
        echo "Container IPs:"
        pulumi stack output container_ips --stack dev 2>/dev/null || true
        echo ""
        echo -e "Next step: configure hosts with Ansible"
        echo "   cd infrastructure/ansible"
        echo "   ansible-playbook -i inventory/hosts.yml playbooks/site.yml"
        ;;
    preview)
        check_prereqs
        echo -e "${BLUE}🔍 Preview infrastructure changes...${NC}"
        cd "$PULUMI_DIR"
        uv sync --quiet 2>/dev/null || true
        pulumi preview --stack dev
        ;;
    destroy)
        check_prereqs
        echo -e "${RED}⚠️  This will DESTROY all ContextUnity containers.${NC}"
        read -r -p "Continue? [y/N] " confirm
        if [ "$confirm" = "y" ] || [ "$confirm" = "Y" ]; then
            cd "$PULUMI_DIR"
            pulumi destroy --yes --stack dev
            echo -e "${GREEN}✅ Infrastructure destroyed.${NC}"
        else
            echo "Aborted."
        fi
        ;;
    output|outputs)
        cd "$PULUMI_DIR"
        pulumi stack output --stack dev --json 2>/dev/null
        ;;
    ssh)
        HOST="${2:-}"
        if [ -z "$HOST" ]; then
            echo "Usage: $0 ssh <container-name>"
            echo ""
            cd "$PULUMI_DIR"
            echo "Available containers:"
            pulumi stack output container_ips --stack dev --json 2>/dev/null | \
                python3 -c "import json,sys; [print(f'  {k}: {v}') for k,v in json.load(sys.stdin).items()]" 2>/dev/null || \
                echo "  (run '$0 up' first)"
            exit 1
        fi
        # Get IP from Pulumi outputs
        cd "$PULUMI_DIR"
        IP=$(pulumi stack output container_ips --stack dev --json 2>/dev/null | \
             python3 -c "import json,sys; print(json.load(sys.stdin).get('$HOST', ''))" 2>/dev/null)
        if [ -z "$IP" ]; then
            echo -e "${RED}❌ Container '$HOST' not found.${NC}"
            exit 1
        fi
        echo -e "${BLUE}🔗 SSH to $HOST ($IP)...${NC}"
        # Try contextunity key first, then default
        if [ -f "$HOME/.ssh/contextunity_ed25519" ]; then
            ssh -i "$HOME/.ssh/contextunity_ed25519" "root@$IP"
        else
            ssh "root@$IP"
        fi
        ;;
    *)
        echo "Usage: $0 [up|preview|destroy|output|ssh <host>]"
        echo ""
        echo "Commands:"
        echo "  up          Create/update LXC containers on Proxmox"
        echo "  preview     Preview changes without applying"
        echo "  destroy     Destroy all containers"
        echo "  output      Show stack outputs (IPs, keys, inventory)"
        echo "  ssh <host>  SSH into a container by name"
        exit 1
        ;;
esac
