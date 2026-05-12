---
title: Router Manifest Examples
description: Canonical ContextUnity router graph manifest patterns.
---

These examples use the clean v1alpha6 graph contract:

- Inline graphs omit `template` and `builtin`; `nodes` and `edges` define the topology.
- `template: yaml:<name>` owns topology in the Router template and accepts `overrides` only.
- `builtin: dispatcher` selects a platform-owned graph.
- `type: llm` is one direct model call.
- `type: agent` is a model call with an explicit tool allowlist.
- `type: tool` executes one `tool_binding`.

## Local Single Tool

```yaml
router:
  default_graph: analytics
  graph:
    analytics:
      nodes:
        - name: planner
          type: llm
          model: openai/gpt-5-mini
          prompt_ref: src/prompts.py::PLANNER_PROMPT

        - name: query_database
          type: tool
          tool_binding: federated:medical_sql

        - name: verifier
          type: llm
          model: openai/gpt-5-mini
          prompt_ref: src/prompts.py::VERIFIER_PROMPT

      edges:
        - from: __start__
          to: planner
        - from: planner
          to: query_database
        - from: query_database
          to: verifier
        - from: verifier
          to: __end__
```

## Local Agent With One Tool

```yaml
router:
  default_graph: assistant
  graph:
    assistant:
      nodes:
        - name: medical_agent
          type: agent
          model: openai/gpt-5-mini
          prompt_ref: src/prompts.py::AGENT_PROMPT
          tools:
            - federated:medical_sql
          config:
            tool_choice: auto
            max_tool_calls: 5

      edges:
        - from: __start__
          to: medical_agent
        - from: medical_agent
          to: __end__
```

## Local Agent With Toolkit

```yaml
router:
  graph:
    research:
      nodes:
        - name: research_agent
          type: agent
          model: openai/gpt-5-mini
          toolkits:
            - MedicalToolkit
          config:
            tool_choice: auto
            max_tool_calls: 8

      edges:
        - from: __start__
          to: research_agent
        - from: research_agent
          to: __end__
```

## YAML Template With Overrides

```yaml
router:
  graph:
    rag:
      template: yaml:retrieval_augmented
      overrides:
        detect_intent:
          config:
            temperature: 0.1
        generate:
          config:
            model: openai/gpt-5-mini
```

`nodes` and `edges` are not valid here. Add or remove nodes by creating a new template or by switching to an inline graph.

## Multi-Graph

```yaml
router:
  default_graph: rag
  toolkits:
    - SearchToolkit

  graph:
    rag:
      template: yaml:retrieval_augmented

    assistant:
      nodes:
        - name: agent
          type: agent
          model: openai/gpt-5-mini
          toolkits:
            - SearchToolkit
      edges:
        - from: __start__
          to: agent
        - from: agent
          to: __end__
```
