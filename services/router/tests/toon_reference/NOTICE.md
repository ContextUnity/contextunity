# TOON reference corpus

This test-only runner resolves the official corpus from the pinned npm package
`@toon-format/spec@4.1.1`. The package is MIT licensed and ships its
`tests/fixtures/` directory. `package-lock.json` records the exact tarball URL
and integrity digest; run `npm ci` in this directory to reproduce the runner.

The runner uses `@toon-format/toon@4.1.1` for both encoding and strict decoding.
It is not imported by Router production code and does not select a runtime
representation.
