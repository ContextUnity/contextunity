# Website — Agent Instructions

Static Zola landing page and documentation portal for [contextunity.com](https://contextunity.com).

## Commands

| Task | Command (from the repository root) |
|---|---|
| Sync docs, build, and check links | `./website/build.sh check` |
| Local preview (`127.0.0.1:1111`) | `./website/build.sh serve` |

## Rules

- Edit platform docs in `docs/`, `README.md`, and `TESTS.md`. `sync-docs.py` generates `website/content/docs/` from them; that directory is gitignored.
- Edit site-only guides in `pages/*.md.in` and the landing page in `templates/index.html`.
- Add a newly published doc to both `ROUTE_MAP` and `main()` in `sync-docs.py`. ADRs are discovered automatically.
- Keep `extra.version` and the banner text in `config.toml` equal to the released version.
- Verify API, command, and feature claims against live source before publishing them.
- Keep `themes/contextunity/` equal to `templates/zola/` of the `contextunity-theme` repository.

## Deployment

`.github/workflows/website.yml` builds the site and deploys it to GitHub Pages on pushes to `main` that change `website/**`, `docs/**`, `README.md`, or `TESTS.md`.
