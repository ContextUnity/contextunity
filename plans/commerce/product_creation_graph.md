# Product Creation Graph & Matcher Pipeline (ContextCommerce x ContextRouter)

## 1. AI Matcher Pipeline Modifications

### 1.1 New Matching Logic
- Semantic Basis Introduced: The `product_type` field (extracted by LLM) is now compared using **trigram similarity** rather than exact matching against Oscar categories/types.
- Fields `brand` and `model` remain strictly exact string matching.
- **Normalized Columns**: Parsed data from the normalizer process are integrated as sortable columns at the end of the `Pending` and `Matched` data grids.

### 1.2 Required Normalization & Contextual Normalizer Behavior
- **During Matching ("Match Products" button)**: The normalizer works as it currently does—breaking the string into structured parts and relying on semantic search (which should have already located the item).
- **In `Pending` and `Matched` Tabs (Dual-Input Normalization)**: When the normalizer is triggered here, it simultaneously passes BOTH product versions (the Oscar canonical product and the Supplier's raw product) to the LLM in a single request. The LLM is instructed to evaluate and select the "best" reference version (title/description). This eliminates the need to normalize both separately and do manual comparisons. 
  - *Goal*: Simply fill the normalized columns with a "golden/reference" title. 
  - *Note*: This auto-run should already be hooked up at the tail end of the Horoshop import process.
- For all *new* products entering the Oscar catalog during matching, running the normalization process is a strict system requirement, ensuring complete canonical data before linking is attempted.

### 1.3 Unmatched Tab Updates
- Normalization (by brand) is explicitly executed as the very first step of the pipeline when working via the Unmatched tab.
- Added a UI help element: A **question mark `[?]` icon** in the header displaying a modal popup that explains the pipeline stages: Normalization ➡️ Trigram Matching ➡️ Exact Match ➡️ LLM Inference.
- Manual normalization triggering buttons are moved to the end of the interface rows.

### 1.4 Gardener Prompt Update (The "Extra" Field)
The `Normalizer` prompt is updated to include an `"extra" (додатково)` field. LLMs are strictly instructed that any descriptive words, specifications, or characteristics found in the supplier's product title that cannot be definitively classified into the specific target schema (e.g. unknown size standards, random numbers, special edition labels) MUST be dumped into this `"додатково"` field. This prevents any data loss from the original title.

---

## 2. Product Creation Modal UI (The Enricher)

Within the `Unmatched` tab, operators can select multiple unlinked items and trigger the **Product Creation Modal**, initiating the mass-creation of canonical catalog items (Oscar products).

**Important Expansion:** This exact same 3-column AI Enricher modal MUST replace the current custom Product Creation window located at the explicit `pim/products/` page. 
- The UI MUST be identical and unified across the entire system. 
- Whether creating from a raw supplier import line (`Unmatched`) or initiating from scratch via `pim/products`, the operator journey goes through this exact modal.
- Text generation by LLM (descriptions, tags, etc.) must inherently support bilingual generation (Ukrainian and English) out of the box, with a UI toggle to preview both.

### Modal Layout (90% Viewport Width)
The modal stacks multiple selected items in a local state memory, allowing the operator to navigate between products without losing data. It supports the creation of Parent/Child structures (e.g. selecting multiple sizes of the same model groups them). The UI is split into 3 vertical columns.

### 2.1 Left Column: Media & Variations
- **Google Image Search Widget**: Automatically initiates an asynchronous web search (`SerpApi` / Google Custom Search) based on the supplier's product name and brand.
- **Image Gallery Preview**: Operators can view image results directly inside the modal and select relevant photos.
- **Staging List**: Selected images drop into a staging list at the bottom of the column. This supports immediate auto-saving/uploading to S3/R2 storage, generating SEO-optimized paths automatically.
- **Naming Inputs**: Each staged image has an input field to append a specific suffix (e.g., "Top View", "Side View"), which concatenates to the final filename.
- **Variations Block**: Automatic or manual creation of `child` variations based on the uploaded images or selected sizes from the data pool.

### 2.2 Middle Column: LLM Normalizer & Perplexity Enricher
- **"Auto-Fill (LLM)" Core Button**: Located at the top right, it triggers the `Normalizer` node. The raw supplier title is parsed and distributed into a structured, editable table beneath the button.
  - *In-Place Updates*: Resolving data through the normalizer immediately updates the rows/UI without requiring a full page reload.
  - *Autocomplete Fields*: The `Type`, `Model`, and `Extra (додатково)` fields feature a lightweight dropdown/autocomplete suggesting previously used/past values (to ensure consistency without heavy table lookups). 
- **Enrichment Transition**: After reviewing the parsed table, the operator initiates the **Enricher**.
- **Perplexity Description Generator**: Uses the `perplexity/sonar` model (credentials injected securely via ContextShield/BrainClient) to generate high-quality, technically accurate product descriptions in two languages (UK/EN).
- **SEO Metadata Preview**: Below the generated description, small input fields display the automatically generated SEO tags (H1, Meta Title, Meta Description, Slug) for final review.

### 2.3 Right Column: Features & NER Technologies
- **LLM Characteristics**: Generates attributes automatically mapped to existing `Oscar ProductClasses` within ContextCommerce, or offers a manual input to define new ones directly in the grid.
- **NER Technologies (ContextRouter Flow)**:
  - The text is passed to an LLM to extract patented brands or material technologies (e.g. `GORE-TEX`, `Vibram`, `YKK`, `Cordura`).
  - An RPC call via BiDi (FastMCP) checks if these technologies exist in the ContextCommerce (Wagtail) database.
  - If a technology is missing, a **Technology Creator (Sub-LLM)** is triggered: It generates a bilingual snippet/article describing the technology, searches for its logo, and automatically provisions it in the database.
- **Tech Tiles**: A visual grid/list at the bottom of the column displays icons and names of all linked technologies.

---

## 3. ContextRouter Graph: `commerce_product_enricher`

The graph follows strict ContextUnity architectural contracts: Isolated nodes using `Pydantic` states, BiDi tool invocation via FastMCP, and gRPC RPC tokenization.

### 3.1 State Definition (`state.py`)

```python
from typing import TypedDict, List, Dict, Any

class ProductEnricherState(TypedDict):
    tenant_id: str
    dealer_products: List[Dict[str, Any]]
    
    # Auth & Configs injected by Shield
    perplexity_api_key: str
    commerce_bidi_token: str
    
    # Internal Node Payloads
    normalized_data: List[Dict[str, Any]]
    google_search_urls: Dict[int, List[str]] # dealer_product_id -> URL list
    descriptions: Dict[int, Dict[str, str]] # localized UK/EN mappings
    seo_metadata: Dict[int, Dict[str, str]]
    
    # Technologies NER State
    extracted_technologies_names: List[str]
    missing_technologies: List[str]
    created_technologies_ids: List[int]
    
    # Output ready for Commerce Push
    mapped_attributes: Dict[int, List[Dict[str, Any]]]

    # Trace Metrics
    trace_id: str
    step_traces: List[Dict[str, Any]]
    total_tokens: int
    errors: List[str]
```

### 3.2 Nodes & Logic (`nodes.py` & `graph.py`)

1. **`init_credentials`**: Fetches tenant-specific credentials (Perplexity keys, Write tokens, SerpApi keys) via ContextShield to strictly isolate execution.
2. **`normalize_raw`**: Executes Gardener's Prompt logic parsing the supplier title into structured data and the mandatory `"додатково"` (Extra) string. Unclassified info is safely stored.
3. **`search_images`**: Executes a Google Image Search via SerpApi/Google Custom Search to retrieve a list of potential image URLs.
4. **`generate_description`**: Triggers the Perplexity LLM. Crafts marketing texts, technical specs and localized SEO meta.
5. **`ner_technologies`**: Standard NER extraction. Identifies entities like patented systems or fabrics from the text.
6. **`verify_technologies_bidi`**: Executes Commerce BiDi tool `verify_technologies` to compare extracted entity sets against the Wagtail DB, isolating the missing ones.
7. **`create_missing_technology_articles` (Conditional Edge)**: For missing elements, runs split LLM generation (Article Generation + Icon Prompt) and immediately pushes them to the CMS via BiDi `create_wagtail_technology`.
8. **`map_attributes`**: Connects raw textual features with explicit `ProductClass` attributes in Oscar.

### 3.3 Strict Prompts / Protocols (Examples)

**`ner_technologies.txt`**
```text
Execute NER (Named Entity Recognition) extraction. Discover all patented technologies, fabric trademarks or systems mentioned in the text (e.g. "GORE-TEX", "YKK", "Vibram", "Primaloft", "Cordura").
Ignore generic terms like "nylon" or "cotton".
Return ONLY an array of strings in JSON format.
[
    "GORE-TEX",
    "Primaloft Silver"
]
```

**`technology_creator.txt`**
```text
Create a brief encyclopedic description for the technology {technology_name}.
Result must strictly match the scheme:
- title_uk, title_en
- content_uk (html paragraphs)
- content_en (html paragraphs)
- query_for_image (string keyword to search the vector/logo)
```
