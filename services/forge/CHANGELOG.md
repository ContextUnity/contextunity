# ContextForge Changelog

## Unreleased

### Forge service cleanup

- Forge provides the dashboard and operational CLI.
- The dashboard renders grids through `GridView(app)` of `grid-view-spec` 2.3. Grid bundles are
  served from `/grid/static/` and need a signed-in operator.
- Saving grid preferences keeps the stored value of every part that the request omits.
- All dashboard colours come from the `obsidian` theme tokens, in the light and dark schemes. The page loads them from the
  `contextunity-theme` files in `dashboard/static/cu-theme`, and follows the system scheme until the
  operator picks one.
- `python-multipart` is a declared dependency; the login form needs it.
