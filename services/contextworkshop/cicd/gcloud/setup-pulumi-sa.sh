#!/bin/bash
# Create a dedicated service account for Pulumi deployments
# Usage: ./setup-pulumi-sa.sh [PROJECT_ID]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(dirname "$(dirname "$SCRIPT_DIR")")"

# Get project ID from argument or environment variable
PROJECT_ID="${1:-${PROJECT_ID:-}}"
if [[ -z "$PROJECT_ID" ]]; then
    echo "Error: PROJECT_ID must be provided as argument or environment variable"
    echo "Usage: ./setup-pulumi-sa.sh [PROJECT_ID]"
    exit 1
fi

SA_ID="pulumi-deployer"
SA_EMAIL="${SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
KEY_FILE="${ROOT_DIR}/pulumi-deployer-key.json"

echo "Setting up Pulumi deployment service account"
echo "   Project: $PROJECT_ID"
echo "   Service Account: $SA_EMAIL"
echo ""

# Step 1: Create service account if it does not exist
echo "1. Creating service account..."
if gcloud iam service-accounts describe "$SA_EMAIL" --project="$PROJECT_ID" >/dev/null 2>&1; then
    echo "   Service account already exists: $SA_EMAIL"
else
    gcloud iam service-accounts create "$SA_ID" \
        --project="$PROJECT_ID" \
        --display-name="Pulumi Infrastructure Deployer" \
        --description="Service account for Pulumi infrastructure deployments"
    echo "   Created service account: $SA_EMAIL"
fi

# Step 2: Grant infrastructure management permissions
echo ""
echo "2. Granting infrastructure management permissions..."

ROLES=(
    "roles/run.admin"
    "roles/compute.admin"
    "roles/compute.viewer"
    "roles/iam.serviceAccountAdmin"
    "roles/resourcemanager.projectIamAdmin"
    "roles/storage.admin"
    "roles/secretmanager.admin"
    "roles/artifactregistry.admin"
    "roles/serviceusage.serviceUsageAdmin"
    "roles/datastore.admin"
    "roles/vpcaccess.admin"
)

for ROLE in "${ROLES[@]}"; do
    echo "   Granting $ROLE..."
    gcloud projects add-iam-policy-binding "$PROJECT_ID" \
        --member="serviceAccount:$SA_EMAIL" \
        --role="$ROLE" \
        --quiet >/dev/null 2>&1 || true
done

# Grant Service Account User on runtime service accounts (if they exist)
# These will be created by Pulumi, so we grant permissions preemptively
echo "   Granting serviceAccountUser on runtime SAs..."
# Get service account IDs from config or use defaults
API_SA_ID="${API_SA_ID:-contextrouter-api-sa}"
FRONTEND_SA_ID="${FRONTEND_SA_ID:-contextrouter-front-sa}"

for SA in "$API_SA_ID" "$FRONTEND_SA_ID"; do
    gcloud iam service-accounts add-iam-policy-binding \
        "${SA}@${PROJECT_ID}.iam.gserviceaccount.com" \
        --member="serviceAccount:$SA_EMAIL" \
        --role="roles/iam.serviceAccountUser" \
        --quiet >/dev/null 2>&1 || echo "   Warning: ${SA} not found (will be created by Pulumi)"
done

# Step 3: Create and download key (break-glass only)
echo ""
echo "3. Creating service account key..."
echo "   WARNING: Service account keys are break-glass only. Prefer Workload Identity Federation for CI/CD."
if [[ -f "$KEY_FILE" ]]; then
    echo "   Key file already exists: $KEY_FILE"
    echo -n "   Overwrite? (y/N): "
    read -r REPLY
    if [[ ! "$REPLY" =~ ^[Yy]$ ]]; then
        echo "   Skipping key creation"
        echo ""
        echo "Done! Use existing key: $KEY_FILE"
        exit 0
    fi
fi

gcloud iam service-accounts keys create "$KEY_FILE" \
    --iam-account="$SA_EMAIL" \
    --project="$PROJECT_ID" \
    --quiet

echo "   Key created: $KEY_FILE"
chmod 600 "$KEY_FILE"

# Step 4: Instructions
echo ""
echo "Service account setup complete!"
echo ""
echo "Next steps:"
echo ""
echo "1. For local development, update your .env file:"
echo "   echo 'GOOGLE_APPLICATION_CREDENTIALS=\"$KEY_FILE\"' >> $ROOT_DIR/.env"
echo ""
echo "2. For CI/CD, configure Workload Identity Federation instead:"
echo "   See: https://cloud.google.com/iam/docs/workload-identity-federation"
echo ""
echo "3. Test deployment:"
echo "   cd $SCRIPT_DIR && pulumi preview --stack dev"
echo ""






