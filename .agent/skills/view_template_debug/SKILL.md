---
name: View Template Debug
description: How to debug and fix Django template rendering issues in Django projects
---

# View Template Debug Skill

Use this skill when Django templates in render incorrectly — showing literal `{{ }}` tags, broken layouts, or template parse errors.

## Root Cause: Tailwind Browser CDN

ContextView uses the **Tailwind CSS browser CDN** (`<script src="https://cdn.tailwindcss.com">`). This CDN scans the DOM client-side and **intercepts curly braces** `{{ }}` in class attributes and text content, preventing Django from rendering them correctly.

## The 4 Template Rules

### Rule 1: Never split `{{ }}` or `{% %}` across lines

Curly brace tags **MUST** be on a single line. Many code formatters (like Prettier or VS Code's default HTML formatter) try to wrap long lines by splitting these tags. In ContextView, this **WILL** break rendering because the Tailwind Browser CDN fails to parse split tags.

```html
<!-- ❌ BROKEN — tag split across lines -->
<span>{{ trace.timing_ms
    }}ms</span>

<!-- ❌ BROKEN — another common formatter split -->
<a href="...">
    {{
    trace.short_id }}</a>

<!-- ✅ CORRECT — always single line -->
<span>{{ trace.timing_ms }}ms</span>
<a href="...">{{ trace.short_id }}</a>
```

**Detection:**
```bash
cd services/contextview
python3 -c "
import re, glob
for fpath in glob.glob('src/templates/dashboard/*.html'):
    with open(fpath) as f:
        for i, line in enumerate(f, 1):
            stripped = line.rstrip()
            if re.search(r'\{\{[^}]*$', stripped) and '}}' not in stripped.split('{{')[-1]:
                print(f'{fpath}:{i}: {stripped[-80:]}')
"
```

**Fix:**
```bash
python3 -c "
import re, glob
for fpath in glob.glob('src/templates/dashboard/*.html'):
    with open(fpath) as f:
        content = f.read()
    original = content
    # Fix {{ }} and {% %} tags split across lines
    for pattern in [r'\{\{(?:[^}]|\}(?!\}))*\}\}', r'\{%(?:[^%]|%(?!\}))*%\}']:
        content = re.sub(
            pattern,
            lambda m: re.sub(r'\s+', ' ', m.group(0)),
            content, flags=re.DOTALL
        )
    if content != original:
        with open(fpath, 'w') as f:
            f.write(content)
        print(f'Fixed tags in: {fpath}')
"
```

### Rule 2: Never put `{{ }}` inside `class=` attributes

Tailwind CDN scans `class` attributes for utility classes. If it finds `{{ variable }}`, it corrupts the parsing for all `{{ bit }}` on the same line or nearby.

```html
<!-- ❌ BROKEN — Tailwind CDN intercepts {{ }} in class="" -->
<span class="cu-badge {{ trace.duration_class }}">{{ trace.timing_ms }}ms</span>

<!-- ✅ CORRECT — use {% if/elif %} for dynamic classes, but keep {% %} on one line -->
<span class="cu-badge {% if trace.timing_ms > 30000 %}cu-badge-rose{% else %}cu-badge-emerald{% endif %}">
    {{ trace.timing_ms }}
</span>
```

### Rule 3: ALWAYS use `|eq:` filter for comparisons (MANDATORY)

**NEVER use `==` in Django templates.** Django 5.x template parser requires spaces around `==`, but formatters, linters, and editors routinely strip them — causing `TemplateSyntaxError`. This applies to **ALL projects** (ContextView, CONTEXTMED/ContextMed, etc.).

Use the custom `|eq:` filter which is immune to formatting changes.

```html
<!-- ❌ FORBIDDEN — will break when formatter removes spaces -->
{% if status == "ok" %}selected{% endif %}
{% if period_filter == 'all' %}selected{% endif %}

<!-- ❌ ALSO BROKEN — Django 5.x rejects == without spaces -->
{% if status=="ok" %}selected{% endif %}

<!-- ✅ MANDATORY — use |eq: filter always -->
{% if status|eq:"ok" %}selected{% endif %}
{% if period_filter|eq:'all' %}selected{% endif %}
{% if period_filter|eq:p %}selected{% endif %}
```

**Detection of broken `==`:**
```bash
grep -rn '==[a-zA-Z"\x27]' src/templates/ | grep -v '!=' | grep '{%'
```

**Automated Fix (Replace `==` with `|eq:`):**
```bash
# Example logic: replace 'variable==value' or 'variable == value' with 'variable|eq:value'
# Note: Always verify brain_filters.py contains the 'eq' filter first.
python3 -c "
import re, glob
for fpath in glob.glob('src/templates/dashboard/*.html'):
    with open(fpath) as f:
        content = f.read()
    # Replace common selection patterns: if x == y or if x==y
    new_content = re.sub(r'\{%\s*if\s+([a-zA-Z0-9._]+)\s*==\s*([a-zA-Z0-9._\"'\'']+)\s*%\}',
                         r'{% if \1|eq:\2 %}', content)
    if new_content != content:
        with open(fpath, 'w') as f:
            f.write(new_content)
        print(f'Fixed comparisons in: {fpath}')
"
```

### Rule 4: Never put `{{ }}` directly as CSS values in `style=` attributes

CSS linters parse `style` attributes and flag `{{ variable }}` as **"property value expected"** — because Django template syntax isn't valid CSS. Use **CSS custom properties** (`--var`) instead: custom properties accept any token, so the linter stays quiet.

```html
<!-- ❌ BROKEN — CSS linter flags "property value expected" -->
<div class="bar" style="width: {{ pct }}%"></div>
<span style="color: {{ item.color }};">text</span>

<!-- ✅ CORRECT — use CSS custom properties -->
<!-- Option A: custom property + stylesheet rule -->
<style>
    .bar[style] { width: calc(var(--pct) * 1%); }
</style>
<div class="bar" style="--pct: {{ pct }}"></div>

<!-- Option B: for colors / simple values, set directly -->
<span style="--item-color: {{ item.color }}; color: var(--item-color);">text</span>

<!-- Option C: if only one dynamic value among static ones -->
<span style="font-weight: 700; --c: {{ item.color }}; color: var(--c);">text</span>
```

**Why this works:**
- `--pct: {{ value }}` is valid CSS — custom properties accept any value
- `calc(var(--pct) * 1%)` converts a bare number into a percentage
- `color: var(--c)` is valid CSS, so the linter is happy

**Detection:**
```bash
# Find Django vars used as CSS property values inside style=""
grep -rn 'style="[^"]*{{' src/templates/ | grep -v '\-\-'
```

**Automated Fix:**
```bash
python3 -c "
import re, glob, os
for fpath in glob.glob('src/templates/**/*.html', recursive=True):
    with open(fpath) as f:
        content = f.read()
    original = content
    # Fix: width: {{ var }}%  →  --pct: {{ var }}  (needs companion stylesheet rule)
    content = re.sub(
        r'style=\"width:\s*(\{\{[^}]+\}\})%\"',
        r'style=\"--pct: \1\"',
        content
    )
    # Fix: color: {{ var }};  →  --c: {{ var }}; color: var(--c);
    content = re.sub(
        r'(?<=[;\"])color:\s*(\{\{[^}]+\}\});',
        r'--c: \1; color: var(--c);',
        content
    )
    if content != original:
        with open(fpath, 'w') as f:
            f.write(content)
        print(f'Fixed inline styles in: {fpath}')
"
```

## Full Validation Script

Run this after ANY template change to verify all templates compile:

```bash
# For ContextView:
cd services/contextview && uv run python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.template.loader import get_template
templates = [
    'base.html', 'dashboard/index.html', 'dashboard/traces.html',
    'dashboard/trace_detail.html', 'dashboard/agents.html',
    'dashboard/agent_detail.html', 'dashboard/events.html',
    'dashboard/event_detail.html', 'dashboard/memory.html',
    'dashboard/memory_events.html', 'dashboard/agent_hierarchy.html',
]
ok = 0
for t in templates:
    try:
        get_template(t)
        print(f'✓ {t}')
        ok += 1
    except Exception as e:
        print(f'✗ {t}: {e}')
print(f'\n{ok}/{len(templates)} templates OK')
"

# For CONTEXTMED/ContextMed:
cd /path/to/contextmed && uv run python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'contextmed.settings')
django.setup()
from django.template.loader import get_template
for t in ['base.html', 'chat/index.html', 'dashboard/index.html']:
    try:
        get_template(t)
        print(f'✓ {t}')
    except Exception as e:
        print(f'✗ {t}: {e}')
"
```

## When to Apply

- After generating templates with AI (they tend to split long lines)
- After refactoring templates
- After any template change that results in literal `{{ }}` showing in browser
- When Django throws `TemplateSyntaxError`
- **ALWAYS when writing `{% if %}` comparisons — use `|eq:` not `==`**
- When CSS linter reports **"property value expected"** on `style=` attributes containing `{{ }}`

## Key File Locations

| File | Purpose |
|------|---------|
| `services/contextview/src/templates/` | ContextView dashboard templates |
| `cu-projects/contextmed/src/templates/` | CONTEXTMED/ContextMed templates |
| `*/templatetags/` | Custom filters including `|eq:` |
