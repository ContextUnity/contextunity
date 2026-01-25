# ContextCommerce: Agent Skills & Tool Definitions

> **Context:** You are developing the **ContextCommerce Backend**.
> **Goal:** Create intelligent agents that manage data within the PIM (Product Information Management) system.
> **Constraint:** Agents operate inside the Django Backend. They affect the **PIM UI (AG-UI)** via HTMX or update the DB directly. They do NOT touch the Nuxt Frontend code.

---

## 0. Architecture Context

### HD Catalog (SSoT)
**Purpose**: Managing the Golden Record of products, brands, and technologies.
**Extended Schema**:
- **Canonical Product**: Atoms (physical specs), Identities (IDs), Prices (retail/sale).
- **Canonical Category & Taxonomy**: Managed via LTREE for deep hierarchies.

### Harvester Module
**Purpose**: Buffering and normalizing raw vendor data within the `harvester.*` schema before matching.

### Integration Contracts
ContextCommerce communicates via gRPC (`contextcore`) for:
- **Router**: Task dispatch and agent orchestration.
- **Brain**: Semantic search for matching and knowledge retrieval.
- **Worker**: Long-running syncs and background research.

---

## 1. The Agent Graph (Roles)

These agents are orchestrated by `ContextRouter` inside the Django application.

### 1. **Overlord** (The Supervisor)
* **Role:** Routes intent within the PIM Chat. Orchestrates multi-step tasks.
* **Skills:**
    * `sync_channel(channel_name)`: Triggers push to external channels (e.g., Horoshop).
* **Example:** User says "Import new prices". Overlord triggers the Harvester task.

### 2. **Matcher** (The Linker)
* **Role:** Connects incoming Raw Data to Canonical Products.
* **Environment:** Background Task OR Matcher UI Page.
* **Workflow:**
    1.  Harvester saves `SupplierProduct`.
    2.  Matcher analyzes `raw_name` + `sku`.
    3.  Matcher queries Oscar DB & ContextBrain.
    4.  **Action:** Creates a link (if 100% sure) OR puts it in `UnmatchedQueue`.

### 3. **Lexicon** (The Researcher)
* **Role:** Background worker that fills the Wiki/Content.
* **Trigger:** New `Brand` or `Technology` created without description.
* **Skills:**
    * `perplexity_search(topic)`: Get facts/specs.
    * `draft_wagtail_page(title, body)`: Creates a Draft Page in the CMS.
* **Output:** User sees a new item in `/manage/review/` queue.

### 4. **Mutator** (The Editor)
* **Role:** Real-time assistant in the PIM Editor.
* **Environment:** Works on the `/manage/product/{id}/` page.
* **Capabilities:**
    * Reads the current form state (snapshot).
    * **Skill: `htmx_update_field(field_id, new_value)`**: Returns HTMX OOB swap to update UI instantly.
    * **Skill: `commit_changes()`**: Saves to DB (creating a Wagtail Revision).

### 5. **Gardener** (The Ontologist)
* **Role:** Background Knowledge Graph builder.
* **Skill: `sync_ontology()`**:
    * Reads `Product` attributes (e.g., "Gore-Tex").
    * Ensures "Gore-Tex" node exists in ContextBrain.
    * Creates edge: `Product -> USES -> Gore-Tex`.

---

## 2. Tool Definitions & API Contracts

### Skill: Harvester Plugin Loader
Logic to load Traverse-specific rules.

```python
# src/harvester/loader.py
def run_traverse_harvester():
    """
    Loads 'plugins.traverse_conf.adapters.TraverseOutdoorAdapter'.
    Fetches XML/JSON.
    Saves to 'SupplierProduct'.
    """
    pass
```

### Skill: Agent-Driven UI Mutation (AG-UI)
How the Mutator agent talks to the PIM interface.

```python
# Tool used by 'Mutator'
def generate_field_update(field_name: str, value: str):
    """
    Generates an HTMX OOB (Out-Of-Band) swap string.
    Target: The Django Template input ID.
    """
    return f"""
    <input type="text" 
           id="id_{field_name}" 
           name="{field_name}" 
           value="{value}" 
           class="updated-by-ai" 
           hx-swap-oob="true">
    """
```

### Skill: Knowledge Graph Sync
How the Gardener maintains the brain.

```python
# Tool used by 'Gardener'
def upsert_graph_node(label: str, properties: dict):
    """
    Updates ContextBrain vector store/graph.
    Example: Label="Brand", Name="Mammut", Origin="Switzerland".
    """
    pass
```

### Skill: Public API Exposure
How data is exposed to Nuxt.

```python
# src/api/serializers.py
class ProductSerializer(serializers.ModelSerializer):
    """
    Standard DRF serializer for Oscar Product.
    Used by Nuxt to render the store.
    """
    price = serializers.ReadOnlyField(source='stockrecords.first.price_excl_tax')
    # ...
```

---

## 3. Developer Workflows

### Scenario A: Adding a Supplier for Traverse
1.  Go to `plugins/traverse_conf/adapters.py`.
2.  Implement `fetch()` method.
3.  ContextCommerce core doesn't change; only the plugin does.

### Scenario B: Editing a Product Description
1.  Open Admin PIM: `localhost:8000/manage/product/55/`.
2.  Open Chat Sidebar.
3.  Type: "Rewrite description based on the 'Gore-Tex' wiki page".
4.  **Mutator** reads Wiki vector, generates text, and *swaps* the `<textarea>` HTML on your screen.
5.  You click "Save" (triggers `commit_changes`).
6.  Nuxt frontend immediately sees the new description via API.