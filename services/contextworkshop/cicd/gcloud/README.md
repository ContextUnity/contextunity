# ContextRouter GCP Infrastructure (Pulumi)

Infrastructure as code for ContextRouter deployments on Google Cloud Platform using Pulumi.

## Overview

This package provides a complete, production-ready Pulumi setup for deploying ContextRouter to GCP. **This example includes both API and Frontend service configurations**, demonstrating a full-stack deployment pattern.

### What's Included

- **API Service**: Cloud Run service for the ContextRouter API backend
  - Vertex AI integration for RAG and LLM operations
  - Firestore database for session and user data
  - Secret Manager integration for runtime secrets
  - VPC connectivity for private resource access

- **Frontend Service**: Cloud Run service for the web frontend
  - Nuxt.js-based user interface
  - API proxy configuration
  - Public access with API authentication
  - Minimal secret access (Sentry only)

- **Infrastructure Components**:
  - **GCP APIs**: Enables required Google Cloud APIs
  - **Networking**: VPC, subnet, VPC Access Connector
  - **IAM**: Service accounts with least-privilege permissions
  - **Storage**: GCS buckets and Firestore database
  - **Secrets**: Secret Manager secrets with secret-level IAM
  - **Services**: Artifact Registry, Cloud Run services (API + Frontend)

> **Note**: You can deploy API-only or Frontend-only by setting `deployment_target` to `"api"` or `"frontend"` in your Pulumi config. However, the Frontend service requires the API service to be deployed for proper configuration.

## Prerequisites

- Python 3.11+
- [Pulumi CLI](https://www.pulumi.com/docs/get-started/install/) installed
- Google Cloud SDK (`gcloud`) installed and authenticated
- Docker installed (for building images)

## Quick Start

### 1. Configure Your Project

Copy the example config file and edit it:

```bash
cp Pulumi.dev.yaml.example Pulumi.dev.yaml
# Edit Pulumi.dev.yaml with your project ID and configuration
```

### 2. Set Up Service Account

**For local development:**

```bash
./setup-pulumi-sa.sh YOUR_PROJECT_ID
export GOOGLE_APPLICATION_CREDENTIALS="/path/to/pulumi-deployer-key.json"
```

**For CI/CD (recommended):**

Use Workload Identity Federation instead of service account keys. See the [CI/CD Setup](#cicd-setup) section below.

### 3. Initialize Stack

```bash
pulumi stack init dev
pulumi config set contextrouter-gcloud:project_id YOUR_PROJECT_ID
# ... set other required config values
```

### 4. Preview and Deploy

```bash
# Preview changes
pulumi preview --stack dev

# Deploy infrastructure
pulumi up --stack dev --yes
```

## Configuration

### Required Configuration

- `project_id`: Your GCP Project ID
- `rag_db_name`: Active RAG datastore name ("blue" or "green")
- `data_store_id_blue`: Blue datastore ID (if using blue-green)
- `data_store_id_green`: Green datastore ID (if using blue-green)

### Optional Configuration

- `region`: GCP Region (default: `us-central1`)
- `rag_gcs_bucket`: GCS bucket for RAG documents (default: `{project_id}-rag-data`)
- `firestore_database_name`: Firestore database name (default: `{project_id}`)
- `artifact_registry_repo`: Artifact Registry repo name (default: `contextrouter-repo`)
- `deployment_target`: Deploy `"all"`, `"api"`, or `"frontend"` (default: `"all"`)
- `api_service_name`: Cloud Run API service name (default: `contextrouter-api`)
- `frontend_service_name`: Cloud Run Frontend service name (default: `contextrouter-frontend`)
- `api_sa_id`: API service account ID (default: `contextrouter-api-sa`)
- `frontend_sa_id`: Frontend service account ID (default: `contextrouter-front-sa`)

### API Service Configuration

The API service includes environment variables for:
- Vertex AI Search (RAG) configuration
- Firestore database connection
- Langfuse observability
- Telegram bot integration
- Google Custom Search Engine (optional)
- Sentry error tracking
- Session management

### Frontend Service Configuration

The Frontend service includes:
- API proxy configuration (routes `/api/*` to API service)
- Sentry error tracking
- Build number injection for version display
- Public access with API authentication via service account

> **Important**: The Frontend service requires the API service to be deployed, as it needs the API service URL for proxy configuration.

## Service Account Separation

This infrastructure follows security-by-design principles with separate service accounts for each component:

- **Deployer SA** (`pulumi-deployer`): Infrastructure deployment only
- **API Runtime SA** (`contextrouter-api-sa`): API service runtime with access to:
  - Vertex AI (RAG and LLM operations)
  - Firestore (session and user data)
  - GCS buckets (RAG document storage)
  - Secret Manager secrets (Langfuse, Telegram, CSE, Session, Sentry)
- **Frontend Runtime SA** (`contextrouter-front-sa`): Frontend service runtime with:
  - Cloud Run invoker permission on API service
  - Secret Manager access (Sentry only)
  - No direct access to Vertex AI, Firestore, or other backend services
- **Secret-level IAM**: Secrets are granted at the secret level, not project-wide
- **No long-lived keys**: Prefer Workload Identity Federation for CI/CD

See `../../contextrouter-plan/pro/cicd-service-account-separation.md` for detailed documentation.

## CI/CD Setup

### Workload Identity Federation (Recommended)

1. **Create Workload Identity Pool:**

```bash
gcloud iam workload-identity-pools create github-pool \
    --project=YOUR_PROJECT_ID \
    --location="global" \
    --display-name="GitHub Actions Pool"
```

2. **Create Provider:**

```bash
gcloud iam workload-identity-pools providers create-oidc github-provider \
    --project=YOUR_PROJECT_ID \
    --location="global" \
    --workload-identity-pool="github-pool" \
    --display-name="GitHub Provider" \
    --attribute-mapping="google.subject=assertion.sub,attribute.actor=assertion.actor,attribute.repository=assertion.repository" \
    --issuer-uri="https://token.actions.githubusercontent.com"
```

3. **Grant Access:**

```bash
gcloud iam service-accounts add-iam-policy-binding \
    pulumi-deployer@YOUR_PROJECT_ID.iam.gserviceaccount.com \
    --project=YOUR_PROJECT_ID \
    --role="roles/iam.workloadIdentityUser" \
    --member="principalSet://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/github-pool/attribute.repository/YOUR_ORG/YOUR_REPO"
```

4. **Configure GitHub Secrets:**

- `WIF_PROVIDER`: `projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/github-pool/providers/github-provider`
- `WIF_SERVICE_ACCOUNT`: `pulumi-deployer@YOUR_PROJECT_ID.iam.gserviceaccount.com`
- `GCP_PROJECT_ID`: Your GCP project ID

5. **Use the Workflow:**

Copy `.github/workflows/pulumi-deploy.yml.example` to `.github/workflows/pulumi-deploy.yml` and customize as needed.

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Pulumi Stack                         │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐            │
│  │  Project │  │ Network  │  │   IAM    │            │
│  │ Services │  │ Resources│  │ Resources │            │
│  └──────────┘  └──────────┘  └──────────┘            │
│                                                          │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐            │
│  │ Storage  │  │ Secrets  │  │ Services  │            │
│  │ Resources│  │ Resources│  │ Resources │            │
│  └──────────┘  └──────────┘  └──────────┘            │
│                                                          │
│  ┌──────────────────────────────────────────────┐      │
│  │         Cloud Run Services                   │      │
│  │                                              │      │
│  │  ┌──────────────┐      ┌──────────────┐    │      │
│  │  │ API Service  │◄─────│Frontend      │    │      │
│  │  │              │      │Service        │    │      │
│  │  │ - Vertex AI  │      │               │    │      │
│  │  │ - Firestore  │      │ - Public      │    │      │
│  │  │ - Secrets    │      │ - API Proxy   │    │      │
│  │  │ - Private     │      │ - Sentry      │    │      │
│  │  └──────────────┘      └──────────────┘    │      │
│  └──────────────────────────────────────────────┘      │
│                                                          │
└─────────────────────────────────────────────────────────┘
```

### Service Communication

- **Frontend → API**: Frontend service account has `roles/run.invoker` on API service
- **API → GCP Services**: API service account has scoped permissions (Vertex AI, Firestore, Storage, Secrets)
- **Both services**: Use VPC Access Connector for private resource access

## Security Best Practices

1. **Never commit service account keys** - Use Workload Identity Federation for CI/CD
2. **Use least-privilege IAM** - Secrets are granted at secret-level, not project-wide
3. **Separate deployer and runtime identities** - Deployer SA cannot access runtime secrets
4. **Enable audit logging** - All privileged operations are logged
5. **Rotate keys regularly** - If you must use keys, rotate them frequently

## Troubleshooting

**Permission denied creating SA:**
```bash
# You need Owner or IAM Admin role
gcloud projects get-iam-policy YOUR_PROJECT_ID \
    --flatten="bindings[].members" \
    --filter="bindings.members:$(gcloud config get-value account)" \
    --format="table(bindings.role)"
```

**Pulumi can't authenticate:**
- Ensure `GOOGLE_APPLICATION_CREDENTIALS` is set (local dev)
- Or ensure Workload Identity Federation is configured (CI/CD)
- Verify `gcloud auth application-default login` (user ADC)

**Frontend can't reach API:**
- Verify API service is deployed (`deployment_target` includes `"api"` or `"all"`)
- Check that Frontend service account has `roles/run.invoker` on API service
- Verify API service URL is correctly passed to Frontend via `NUXT_API_PROXY_TARGET`

**API service can't access secrets:**
- Verify API service account has secret-level IAM bindings
- Check secret names match exactly (case-sensitive)
- Ensure service account email matches Pulumi output

## License

See parent repository license.

