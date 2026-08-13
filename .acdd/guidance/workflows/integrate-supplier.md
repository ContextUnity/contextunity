# Commerce supplier integration

**Owner:** `extensions/commerce`. Supplier ingestion is a Commerce domain
procedure; generic ACDD controls only its evidence lifecycle.

## Configure the supplier

Add `<supplier-code>.toml` to the consuming project's `harvester/config/`, or
set `HARVESTER_CONFIG_DIR` to the directory. The authoritative models are
`SupplierConfig` and `SourceConfig` in
`extensions/commerce/src/contextunity/commerce/harvester/config.py`.

Minimal shape:

```toml
name = "Supplier name"
dealer_code = "supplier-code"

[[sources]]
id = "primary"
type = "http"
url = "https://supplier.example/feed.xlsx"
format = "xlsx"
currency = "UAH"
```

A `Dealer.config` record may supply sources when TOML is absent and may override
TOML `field_map` and `fx_rates`. Verify that precedence in
`management/commands/_harvest/config_loader.py` before changing it.

## Extend fetch or transform behavior

Prefer the built-in registry entries under `harvester/fetchers/` and
`harvester/transformers/`. New implementations must subclass the corresponding
base, use `@Registry.register_fetcher(<type>)` or
`@Registry.register_transformer(<format>)`, and be imported by autodiscovery.
Project-specific modules are loaded through `HARVESTER_MODULES`; do not recreate
the removed `SupplierRegistry` API or old `src/harvester/...` layout.

## Run the live pipeline

The extension ships Django management commands, not a standalone `harvester`
executable. Invoke them through the consuming project's `manage.py`:

```text
harvest --supplier <code> [--force] [--project <path>]
harvest --all [--force] [--project <path>]
```

The command can fetch remote data and persist `Dealer`/`DealerProduct` state.
Bound the first verification to one supplier and use controlled fixtures. After
harvest, route normalization and images through
[commerce-gardener.md](commerce-gardener.md) and
[commerce-image-pipeline.md](commerce-image-pipeline.md).

## Evidence

Inspect and test the selected fetcher, transformer, field map, duplicate/force
behavior, persistence transaction, and error path. Keep supplier credentials and
feed payloads out of task receipts. ContextUnity source/docs are not a
MemPalace corpus; only Planner changes use Planner's `mempalace` sync procedure.
