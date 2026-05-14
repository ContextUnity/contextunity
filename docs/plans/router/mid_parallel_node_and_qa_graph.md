# Parallel Node + QA Graph — Design Sketch v2

## Розділення

| # | Що | Рівень | Відповідальність |
|---|-----|--------|-----------------|
| 1 | `type: parallel` | Node executor (примітив) | Fan-out N×M LLM-викликів, зібрати результати в артефакт |
| 2 | QA test graph | Graph template + `router_assert` platform tool | Перевірка результатів, scoring, reporting |

---

## 1. Parallel Node — Generic Primitive

### Що робить

Бере матрицю `inputs × models`, виконує паралельно, збирає **один структурований артефакт** на вихід. Результат потрапляє в `dynamic` і йде далі по графу як будь-який інший node output.

### Маніфест

```yaml
nodes:
  batch_enrichment:
    type: parallel
    concurrency: 10
    model:
      - gpt-4o
      - claude-sonnet-4-20250514

    # Inputs — звідки брати список
    # Варіант A: inline
    inputs:
      - "Опишіть характеристики трекінгових палиць Leki Makalu"
      - "Опишіть характеристики намету MSR Hubba Hubba"
      - "Опишіть характеристики рюкзака Osprey Atmos 65"

    # Варіант B: з state (попередня нода згенерувала список)
    # input_key: "dynamic.product_descriptions"

    # Prompt template (опціонально — якщо inputs це дані, а не промпти)
    prompt_template: "Enrich the following product: {input}"

    # Що потрапить на вихід
    state_output_key: "dynamic.batch_results"

    config:
      system_prompt: "You are a product expert."
      temperature: 0.3
      max_tokens: 500
```

### Output format

```python
# dynamic.batch_results після виконання:
{
    "matrix": [
        {
            "input": "Опишіть характеристики...",
            "model": "gpt-4o",
            "output": "Трекінгові палиці Leki Makalu...",
            "latency_ms": 320,
            "tokens_used": 145,
            "error": None,
        },
        {
            "input": "Опишіть характеристики...",
            "model": "claude-sonnet-4-20250514",
            "output": "Leki Makalu — це...",
            "latency_ms": 280,
            "tokens_used": 132,
            "error": None,
        },
        # ... N × M результатів
    ],
    "summary": {
        "total": 6,
        "succeeded": 6,
        "failed": 0,
        "avg_latency_ms": 245,
    }
}
```

### Що НЕ робить parallel node

- Не перевіряє assertions — це задача downstream ноди
- Не знає про PII quality — PII masking це інфраструктура (secure_node)
- Не рендерить CLI output — це задача CLI runner

---

## 2. QA Test Graph — Template

### Концепція

QA тестування — це **звичайний граф**, який використовує `parallel` ноду + `router_assert` platform tool.

```
parallel → assert → [optional: evaluator LLM]
```

### Маніфест

```yaml
# manifests/tests/pii_quality.yml
name: pii-masking-qa
version: "1.0"

nodes:
  run_prompts:
    type: parallel
    concurrency: 5
    pii_masking: true
    model:
      - gpt-4o
      - claude-sonnet-4-20250514
      - gemini-2.5-flash
    inputs:
      - text: "Зателефонуйте john@example.com для консультації"
        pii_values: ["john@example.com"]
      - text: "Номер пацієнта: +380991234567"
        pii_values: ["+380991234567"]
      - text: "Доктор Іваненко призначив лікування"
        pii_values: ["Іваненко"]
    state_output_key: "dynamic.test_results"

  check_results:
    type: platform
    tool_binding: "platform:router_assert"
    config:
      state_input_key: "dynamic.test_results"
      rules:
        - type: no_pii_leak       # pii_values не з'являються в output
        - type: roundtrip         # deanonymize(anonymize(x)) == x
        - type: max_latency_ms
          value: 5000
      state_output_key: "dynamic.assertion_report"

  # Опціонально: LLM-based evaluation
  evaluate:
    type: llm
    model: gpt-4o
    config:
      system_prompt: |
        You are a QA evaluator. Analyze the test results and assertion report.
        Provide a summary with recommendations.
      state_input_key: "dynamic.assertion_report"
      state_output_key: "final_output"

edges:
  - from: START
    to: run_prompts
  - from: run_prompts
    to: check_results
  - from: check_results
    to: evaluate
  - from: evaluate
    to: END
```

### router_assert — Platform Tool

```python
# platform_tools/assert.py
# Реєструється як "router_assert"
# Приймає: batch_results + rules
# Повертає: assertion_report

{
    "passed": 11,
    "failed": 1,
    "total": 12,
    "failures": [
        {
            "input": "Доктор Іваненко...",
            "model": "gpt-4o",
            "rule": "no_pii_leak",
            "detail": "'Іваненко' found in anonymized output",
        }
    ],
    "exit_code": 1,  # 0 = all pass, 1 = has failures
}
```

---

## Production Use Case (не QA)

Parallel node — generic. Батч-збагачення продуктів:

```yaml
nodes:
  generate_descriptions:
    type: parallel
    concurrency: 10
    model:
      - gpt-4o
    input_key: "dynamic.products"          # список з попередньої ноди
    prompt_template: |
      Generate a product description for: {input.name}
      Category: {input.category}
    state_output_key: "dynamic.descriptions"

  pick_best:
    type: llm
    model: claude-sonnet-4-20250514
    config:
      system_prompt: "Compare these descriptions and pick the best one per product."
      state_input_key: "dynamic.descriptions"
      state_output_key: "final_output"

edges:
  - from: START
    to: generate_descriptions
  - from: generate_descriptions
    to: pick_best
  - from: pick_best
    to: END
```

---

## CLI

```bash
# QA-режим (test graph, exit code matters)
cu router test manifests/tests/pii_quality.yml --verbose

# Production batch (звичайний запуск графа)
cu router run manifests/batch/enrich_products.yml --input products.json
```

`cu router test` — wrapper навколо `cu router run` який:
- Перевіряє `exit_code` з assertion report
- Рендерить pass/fail таблицю
- Повертає exit code для CI

---

## Архітектура

```
                    ┌─────────────────────────┐
                    │     Graph Compiler       │
                    │  (reads manifest)        │
                    └──────────┬──────────────┘
                               │
              ┌────────────────┼─────────────────┐
              │                │                  │
              ▼                ▼                  ▼
     ┌─────────────┐  ┌──────────────┐  ┌──────────────┐
     │ parallel     │  │ platform     │  │ llm          │
     │ node executor│  │ node executor│  │ node executor│
     │              │  │              │  │              │
     │ asyncio.gather  │ router_assert│  │ evaluator    │
     │ N×M calls   │  │ (platform    │  │ (optional)   │
     │              │  │  tool)       │  │              │
     └──────┬──────┘  └──────┬───────┘  └──────┬───────┘
            │                │                  │
            │   ┌──── secure_node ────┐         │
            │   │ PiiSession (AES)    │         │
            │   │ hide → LLM → reveal │         │
            │   └─────────────────────┘         │
            │                │                  │
            ▼                ▼                  ▼
     ┌───────────────────────────────────────────────┐
     │                  GraphState                    │
     │  dynamic.test_results → dynamic.assertion_report → final_output
     └───────────────────────────────────────────────┘
```

## Що реалізувати

| # | Компонент | Scope |
|---|-----------|-------|
| 1 | `ParallelNodeExecutor` | `cortex/compiler/node_executors/parallel.py` — generic fan-out |
| 2 | `router_assert` platform tool | `cortex/compiler/platform_tools/assert.py` — rule checker |
| 3 | Manifest schema: `type: parallel` | `matrix`, `inputs`, `input_key`, `prompt_template`, `concurrency` |
| 4 | CLI: `cu router test` | Thin wrapper + rich output + exit code |
