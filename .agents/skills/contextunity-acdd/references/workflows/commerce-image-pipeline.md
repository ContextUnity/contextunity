# Commerce image synchronization

**Owner:** `extensions/commerce`. Image behavior is defined by the live
Commerce code and the host Django storage configuration, not by this reference.

## Operator contract

The shipped Django command is `sync_images`:

```text
sync_images [--source dealer|horoshop|all] [--dealer <code>]
            [--upc <value>] [--limit <n>] [--retry-errors]
            [--dry-run] [--concurrency <n>] [--batch-size <n>]
```

Run it through the host project's `manage.py`. Start with `--dry-run`, select one
source, and bound the first run with `--limit`. `--retry-errors` retries records
already marked as failed; without `--dry-run` the command downloads remote
content, writes storage objects, and updates image metadata.

## Source authorities

- command, defaults, and state transitions: `extensions/commerce/src/contextunity/commerce/harvester/management/commands/sync_images.py`
- processing and path helpers: `extensions/commerce/src/contextunity/commerce/core/images.py`
- asynchronous image tasks: `extensions/commerce/src/contextunity/commerce/tasks/images.py`
- settings/storage integration: the consuming Django project's `STORAGES` configuration
- domain operating rules: `extensions/commerce/AGENTS.md`

Do not document invented `ImagePipeline` or `check_missing_images` APIs. Storage
paths, formats, quality, and retry behavior must be cited from current code and
focused tests because they can differ by dealer and Oscar/Horoshop source.

## Verification

Verify the selected source with a bounded dry run, then cover successful upload,
idempotent skip, failed-download persistence, and the active storage backend.
Never expose storage credentials in task evidence or logs.
