# Docker / Compose operations (ContextUnity)

**Leading word:** bounded refresh of the stack you need.

Use for Compose up/rebuild/logs and network pytest image — not for lane
vocabulary ([testing.md](testing.md) owns that).

## Common

```bash
# from contextunity/
docker compose up -d postgres
docker compose logs -f <service>
# network-bound pytest helper when host ports blocked:
bash infrastructure/docker/pytest-network.sh <pytest-args>
```

Prefer the smallest service set for the proof. Full mesh only for intentional E2E.

## Done

Required containers healthy for the claimed lane; no leftover one-off compose edits committed by accident.
