# Implementation Plan: Full Dealer Management Interface

This plan outlines the creation of a professional Dealer Management page in contextunity.commerce. The goal is to move from static file-based configurations to dynamic, visual management of suppliers, fetchers, and transformers.

## 1. Professional Dealer Configuration Interface
- **Visual Mapping Editor**: A drag-and-drop or dropdown-based interface to map source fields (from XML/CSV/XLSX) to system fields (SKU, Name, Price, Stock, Category).
- **Fetcher Configuration**: UI to configure fetcher types (HTTP, FTP, Email), auth credentials, and schedule.
- **Transformer Logic Customization**: Ability to define custom logic per supplier without editing code (e.g., regex for SKU, math for price multipliers).

## 2. LLM-Assisted Configuration
- **Auto-Mapping**: Using LLM to analyze a sample of the input file and automatically suggest the best mapping.
- **Code Generation**: Allow AI to generate specialized transformer logic snippets for complex edge cases directly from the UI.

## 3. Advanced Statistics & History
- **Import History**: Detailed log of every fetch/transform operation with success/fail metrics and error drill-down.
- **Brand Management**: List of brands associated with the dealer with the ability to map them to global brands.
- **Product Coverage**: Visual breakdown of product status (Raw, Normalized, Matched, Ignored) per dealer.

## 4. Technical Architecture
- **API Endpoints**: New REST API for saving/loading complex dealer configs.
- **Task Integration**: Integration with Django-Q or Celery for triggering harvests manually from the UI.
- **JSON Schema Validation**: Strict validation for configurations to ensure reliability.

## 5. UI/UX Refinement
- **Professional Dashboard**: Dark mode by default, high information density (similar to AG Grid / PIM style).
- **Interactive Previews**: Show a preview of the transformed data immediately as the user edits the mapping.
