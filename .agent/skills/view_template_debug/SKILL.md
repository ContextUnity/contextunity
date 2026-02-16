---
name: View Template Debug
description: How to debug and fix Django template rendering issues in ContextView dashboard
---

# View Template Debug Skill

Use this skill when Django templates in ContextView render incorrectly — showing literal `{{ }}` tags, broken layouts, or template parse errors.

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

### Rule 3: Use `|eq:` filter for robust comparisons

Django's template parser requires spaces around `==`. However, **many code formatters and linters strip these spaces** inside HTML attributes, causing `TemplateSyntaxError`. 

To solve this permanently, use the custom `|eq:` filter from `brain_filters.py`.

```html
<!-- ❌ UNRELIABLE — formatter may strip spaces around == -->
{% if status == "ok" %}selected{% endif %}

<!-- ✅ PERMANENT FIX — immune to space removal -->
{% if status|eq:"ok" %}selected{% endif %}
```

**Detection of broken `==`:**
```bash
grep -n '==[a-zA-Z"]' src/templates/dashboard/*.html | grep -v '!='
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

## Full Validation Script

Run this after ANY template change to verify all templates compile:

```bash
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
```

## When to Apply

- After generating templates with AI (they tend to split long lines)
- After refactoring templates
- After any template change that results in literal `{{ }}` showing in browser
- When Django throws `TemplateSyntaxError`

## Key File Locations

| File | Purpose |
|------|---------|
| `services/contextview/src/templates/dashboard/*.html` | Dashboard templates |
| `services/contextview/src/templates/base.html` | Base template with Tailwind CDN |
| `services/contextview/src/dashboard/views/` | View functions providing context |
| `services/contextview/src/dashboard/templatetags/` | Custom filters |
