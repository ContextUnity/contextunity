# GCS FUSE for Taxonomy and Graph Assets

## Goal

Store taxonomy, ontology, and knowledge graph in GCS bucket with Cloud Run GCS FUSE mount. Enables updating these assets without redeploying the API.

## Current State

- Assets baked into Docker image at build time
- Requires image rebuild when taxonomy/ontology changes
- `CONTEXTROUTER_ASSETS_PATH` env var controls asset location

## Target State

- Assets stored in GCS bucket
- Cloud Run mounts bucket via GCS FUSE
- Ingestion pipeline uploads directly to GCS
- API reads from mounted volume
- Zero-downtime asset updates

## Files Affected

- `apps/api/Dockerfile` - Remove asset COPY, set mount path
- `packages/martinelli-gcloud/` - Add GCS bucket, IAM for service account
- `docker-compose.yml` - Local dev mount simulation
- `packages/contextrouter/src/contextrouter/ingestion/upload_providers/` - Add GCS asset upload

## Implementation Steps

### Phase 1: GCS Bucket Setup

1. Create GCS bucket for assets (e.g., `{project}-rag-assets`)
2. Configure IAM: Cloud Run service account needs `roles/storage.objectViewer`
3. Upload initial assets:
   ```bash
   gsutil cp taxonomy.json gs://{bucket}/ingestion/
   gsutil cp ontology.json gs://{bucket}/ingestion/
   gsutil cp knowledge_graph.pickle gs://{bucket}/ingestion/
   ```

### Phase 2: Cloud Run GCS FUSE

1. Enable GCS FUSE on Cloud Run service
2. Mount bucket to `/mnt/assets`
3. Set `CONTEXTROUTER_ASSETS_PATH=/mnt/assets/ingestion`

Pulumi/Terraform config:
```python
cloud_run_service = gcp.cloudrunv2.Service(
    "api",
    template=gcp.cloudrunv2.ServiceTemplateArgs(
        containers=[gcp.cloudrunv2.ServiceTemplateContainerArgs(
            image=image_url,
            envs=[
                gcp.cloudrunv2.ServiceTemplateContainerEnvArgs(
                    name="CONTEXTROUTER_ASSETS_PATH",
                    value="/mnt/assets/ingestion",
                ),
            ],
            volume_mounts=[
                gcp.cloudrunv2.ServiceTemplateContainerVolumeMountArgs(
                    name="assets",
                    mount_path="/mnt/assets",
                ),
            ],
        )],
        volumes=[
            gcp.cloudrunv2.ServiceTemplateVolumeArgs(
                name="assets",
                gcs=gcp.cloudrunv2.ServiceTemplateVolumeGcsArgs(
                    bucket=assets_bucket.name,
                    read_only=True,
                ),
            ),
        ],
    ),
)
```

### Phase 3: Ingestion Pipeline Integration

1. Add `--upload-assets` flag to ingestion CLI
2. After taxonomy/ontology/graph generation, upload to GCS:
   ```python
   # In upload stage or new assets_sync stage
   gsutil cp taxonomy.json gs://{bucket}/ingestion/
   gsutil cp ontology.json gs://{bucket}/ingestion/
   gsutil cp knowledge_graph.pickle gs://{bucket}/ingestion/
   ```
3. Cloud Run instances pick up changes on next request (GCS FUSE caching)

### Phase 4: Local Development

For docker-compose, simulate with volume mount:
```yaml
services:
  api:
    volumes:
      - ./assets/ingestion:/mnt/assets/ingestion:ro
    environment:
      - CONTEXTROUTER_ASSETS_PATH=/mnt/assets/ingestion
```

## Considerations

- **GCS FUSE caching**: Default cache TTL is 60s. For immediate updates, may need cache invalidation or shorter TTL.
- **Cold start**: First read from GCS FUSE adds latency. Consider preloading in startup.
- **Costs**: GCS FUSE reads count as GCS operations. Minimal for small files.
- **Fallback**: If mount fails, API should degrade gracefully (taxonomy_loader already handles missing files).

## Success Criteria

- [ ] Assets stored in GCS bucket
- [ ] Cloud Run mounts bucket successfully
- [ ] API loads taxonomy/ontology/graph from mount
- [ ] Ingestion pipeline can update assets in GCS
- [ ] Local dev works with volume mount
- [ ] No image rebuild needed for asset updates

