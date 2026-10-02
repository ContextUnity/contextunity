---
title: "Django template rendering"
doc_type: guide
---

# Django template rendering

This runbook applies to the optional Commerce extension. ContextForge does not
use Django templates.

## Current rules

- Use Django's supported template syntax, including normal comparisons such as
  `{% if value == "x" %}`.
- Keep a template tag on one logical tag; splitting `{% ... %}` across injected
  fragments or malformed delimiters causes parser errors.
- Load static assets through `{% load static %}` and the extension's local
  assets. Commerce ships a local Tailwind browser bundle at
  `pim/static/pim/js/vendor/tailwindcss.js`; do not add a public CDN dependency.
- Do not document or use an `eq` filter unless a registered template tag module
  actually provides it.
- Preserve auto-escaping. Mark content safe only after an explicit sanitization
  boundary and tests.

## Verification

Use the Commerce extension's Django test settings and template/view tests from
its `AGENTS.md`/test configuration. At minimum, render the changed template,
exercise each conditional branch, and assert escaping for user-controlled data.

Avoid repository-wide regex rewrites of template syntax. Django templates are
not Python, HTML, or Jinja; parser-aware or targeted edits are safer and easier
to review.
