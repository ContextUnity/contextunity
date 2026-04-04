# ContextGrid

ContextGrid is a reusable Django application providing professional, feature-rich AG-Grid implementations with built-in TailwindCSS styling, HTMX support, state management, and custom advanced plugins.

## Features
- **Smart Filter (Розумний фільтр):** A powerful plugin for dictionary columns enabling multi-select with instant text search across all values.
- **Advanced Smart Search:** A highly capable quick filter that evaluates complex query logic:
  - `;` (semicolon) combines parameters via **OR** logic across groups.
  - `,` (comma) combines filters via **AND** logic (all tokens must match).
  - `-` (minus) for strict exclusion.
  - Spaces are treated as literal characters and do not break strings.
- **Native i18n Support:** Fully translated UI strings via Django `{% trans %}` tags (shipped with a `.po`/`.mo` localization bundle).
- **Column Management:** Built-in modal for pinning, reordering, and toggling column visibility.
- **State Persistence:** Automatically saves your grid configuration (column widths, sort order, visible columns, applied presets, and active searches) continuously via `localStorage` and optionally syncs it back to a Django `/api/` using `fetch`.
- **Drag & Drop Reordering:** SortableJS integration for intuitive column reordering.

---

## Installation

1. Add `"contextgrid"` to `INSTALLED_APPS` in your Django `settings.py`:
```python
INSTALLED_APPS = [
    # ...
    "contextgrid",
    # ...
]
```

2. Make sure you load the AG-Grid styling assets and ContextGrid CSS variables inside your `<head>` or base template.

---

## Bootstrapping a Data Grid (Integration Example)

Here is a comprehensive example showing how to initialize ContextGrid in a standard Django Template. 

### 1. Configure the Grid in your Template

Define your column setup, grid structure, and import ContextGrid components:

```html
<!-- my_template.html -->
<div class="h-full flex flex-col bg-[--cm-bg]">
    
    <!-- Include Toolbar and Modal from ContextGrid -->
    {% include 'contextgrid/toolbar_and_modal.html' with grid_id="reportsGrid" %}

    <!-- Grid Container -->
    <div id="gridContainer" class="flex-1 min-h-0 ag-theme-quartz w-full text-sm"></div>

    <!-- Define the Logic -->
    {% include 'contextgrid/plugins/smart_filter.html' %}
    {% include 'contextgrid/plugins/advanced_search.html' %}

    <script>
        const columnDefs = [
            { headerName: "ID", field: "id", width: 90, pinned: 'left' },
            { headerName: "Patient Name", field: "patient", width: 250 },
            { 
                headerName: "Department", 
                field: "department", 
                width: 250,
                // Assign a ContextGrid Menu Group for the configuration modal
                menuGroup: "Location", 
                // Enable the Smart Filter!
                filter: 'customSetFilter' 
            }
        ];

        const reportsGridOptions = {
            components: {
                customSetFilter: ContextGridSmartFilter
            },
            columnDefs: columnDefs,
            rowData: null, // Often loaded dynamically later via onGridReady
            defaultColDef: {
                sortable: true,
                filter: true,
                resizable: true,
            },
            // Enable ContextGrid's Advanced Quick Filter Matcher
            quickFilterMatcher: window.createContextGridAdvancedSearch('#ag-quick-filter-reportsGrid'),
            
            // Best Practice: Fetch data natively after ContextGridManager automatically mounts the Grid
            onGridReady: function(params) {
                // E.g. call a function to fetch from /api/reports/
                if (typeof loadMyData === 'function') loadMyData();
            }
        };
    </script>
    
    <!-- Initialize the ContextGridManager -->
    {% include 'contextgrid/scripts.html' with grid_id="reportsGrid" container_id="gridContainer" options_var="reportsGridOptions" %}
</div>
```

### 2. Loading Data

You can populate `rowData` easily using `fetch` or an HTMX payload:

```javascript
fetch('/api/reports/')
    .then(response => response.json())
    .then(data => {
        const manager = window['reportsGridManager'];
        if (manager && manager.gridApi) {
            manager.gridApi.setGridOption('rowData', data.items);
            // The ContextGridManager automatically updates row count labels!
        }
    });
```

---

## Configuring Columns & Groups

The `menuGroup` property defined in your `columnDefs` is powerful. `ContextGridManager` reads `menuGroup` (or `contextGroup`) from each column definition to automatically group columns in the floating column selector modal.

```javascript
const columnDefs = [
    { field: 'hospital', hide: false, menuGroup: 'Facility Info' },
    { field: 'department', hide: true, menuGroup: 'Facility Info' },
    { field: 'cost', hide: false, menuGroup: 'Financials' },
]
```

You can define the intended display order of these groups by passing `groups_order` to the template:

```html
{% include 'contextgrid/scripts.html' with grid_id="myGrid" groups_order="Facility Info,Financials" %}
```

### Group Visibility Controls
Inside the Column Configuration modal, each group automatically features three bulk visibility controls:
- **Всі (All):** Instantly displays every column within the group.
- **Жодної (None):** Hides every column within the group.
- **Стандарт (Standard):** Cleverly resets the group's visibility to match the exact `hide` properties defined in your original `columnDefs` array. This allows users to easily revert to the factory-default view without needing to reload the entire grid.

---

## Smart Filter Plugin (Розумний Фільтр)

The **Smart Filter** (`ContextGridSmartFilter`) replaces AG-Grid's default text filter with a specialized multi-select GUI for dictionary columns. 

**How it works:**
1. **Dynamic Extractor:** Analyzes all row data currently in the grid and generates a unique, deduplicated `Set` of available dictionary values.
2. **Instant Search:** Provides a text bar that instantly filters the multi-select options inside the modal itself.
3. **Dynamic Sorting:** Selected items are automatically pushed to the top of the list above a visual separator, ensuring users immediately see active filters without scrolling.
4. **Visual Feedback:** Activating the filter force-highlights the column's AG-Grid filter icon (`ag-header-cell-filtered`) ensuring clear UI state.
5. **Optimized Update Engine:** Listens to global filter changes to ensure cross-filtering functions perfectly (excluding values already filtered out by another column, if non-active).

**Example Usage:**
```javascript
{ 
    headerName: "Diagnostic Category", 
    field: "diagnostic_category", 
    filter: 'customSetFilter' 
}
```

---

## ContextGridManager Architecture

At the heart of the library lies the `ContextGridManager` Javascript class. Initiated via `scripts.html`, it:
- Mounts and persists `agGridState_[gridId]` automatically within `localStorage`.
- Automatically re-applies `<column pinned state>`, widths, and visibility filters.
- Debounces save operations efficiently on resize (`onColumnResized(e.finished)`).
- Automatically catches HTMX AJAX navigation reboots to safely destroy and re-mount Grid objects, preventing memory leaks in SPAs.
