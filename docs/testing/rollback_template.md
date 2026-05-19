# Rollback Template

## Trigger Condition
[Define what event or failure rate triggers the rollback]

## Execution Steps
1. [Step 1: E.g., Reverse migrations: `alembic downgrade ...`]
2. [Step 2: E.g., Restore previous Docker image tag]
3. [Step 3: E.g., Flush impacted Redis caches]

## Verification
- [ ] Confirm service health endpoint returns `200 OK`.
- [ ] Confirm no orphaned tenant data remains.
