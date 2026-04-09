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

1. Add `"django_grid_table"` to `INSTALLED_APPS` in your Django `settings.py`:
```python
INSTALLED_APPS = [
    # ...
    "django_grid_table",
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
    {% include 'django_grid_table/toolbar_and_modal.html' with grid_id="reportsGrid" %}

    <!-- Grid Container -->
    <div id="gridContainer" class="flex-1 min-h-0 ag-theme-quartz w-full text-sm"></div>

    <!-- Define the Logic -->
    {% include 'django_grid_table/plugins/smart_filter.html' %}
    {% include 'django_grid_table/plugins/advanced_search.html' %}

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
    {% include 'django_grid_table/scripts.html' with grid_id="reportsGrid" container_id="gridContainer" options_var="reportsGridOptions" %}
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
{% include 'django_grid_table/scripts.html' with grid_id="myGrid" groups_order="Facility Info,Financials" %}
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

## ContextGridManager Architecture & LocalStorage Persistence

At the heart of the library lies the `ContextGridManager` Javascript class. Initiated via `scripts.html`, it provides a seamless bridge between AG-Grid, your DOM, and the browser's persistent storage.

### State Persistence (`localStorage`)
The manager automatically saves `agGridState_[gridId]` natively to your browser's `localStorage`. This guarantees that if a user navigates away and returns later, their layout remains exactly as they left it. 

**What gets persisted:**
- **Column State**: Ordering, pinned status, widths, and visibilities (saved instantly on `columnMoved`, `columnResized` (when finished)).
- **Filter Models**: Every column filter (including Smart Filter values) and sorting rules are captured on `sortChanged` and `filterChanged`.
- **Global Search (`q`)**: Any typed parameters in the Smart Search box (`ag-quick-filter`) are saved and aggressively re-applied on mount.

## Data Fetching & Proper HTMX Integration

### The HTMX Remounting Challenge
ContextGrid often runs within an HTMX-driven single-page application (SPA). When HTMX swaps out the `<main>` container:
1. The physical `div#gridContainer` is wiped from the browser's DOM.
2. However, singletons or global window variables like `window.myGridManager` (and its internal `gridApi`) **stay in memory**.

**How ContextGrid solves this automatically:**
During initialization (`startUp` hook), if ContextGridManager detects that it already holds a `gridApi` reference, but the mounting `div` has no children (meaning it was freshly swapped in by HTMX), it automatically **destroys** the old "zombie" API object and re-initializes a fresh AG-Grid instance bound to the new DOM layout, while preserving and immediately re-applying the `localStorage` setup.

### Proper Fetch Handlers & Resetting State

Because ContextGrid handles its own mounts and re-mounts silently, you should abstract your data-fetching logic into a generic global function. This is especially important for buttons like "Refresh", which should also clear filters.

**Example `fetchData` function with state clearing:**
```javascript
// This function can be safely called from onGridReady AND from UI buttons
function fetchData(resetFilters = false) {
    const manager = window['reportsGridManager'];
    if (!manager || !manager.gridApi) return;
    
    // Clear state before fetching if requested (e.g., user hits a Refresh button)
    if (resetFilters) {
        manager.gridApi.setFilterModel(null); // Clears Smart Filters
        
        const searchInput = document.getElementById('ag-quick-filter-reportsGrid');
        if (searchInput) searchInput.value = '';
        manager.gridApi.setGridOption('quickFilterText', ''); // Clears Global Q
        
        // Example: Drop ?q= from URL if using query sync
        const url = new URL(window.location);
        if (url.searchParams.has('q')) {
            url.searchParams.delete('q');
            window.history.replaceState({}, '', url);
        }
        
        // Force-save the wiped state back to localStorage
        manager.saveGridState();
    }

    manager.gridApi.showLoadingOverlay();
    
    fetch('/api/reports/')
        .then(res => res.json())
        .then(data => {
            manager.gridApi.setGridOption('rowData', data.items);
            manager.gridApi.hideOverlay();
            
            // Post-fetch check: restore quick filter from URL if needed
            const q = new URLSearchParams(window.location.search).get('q');
            if (q) {
                document.getElementById('ag-quick-filter-reportsGrid').value = q;
                manager.gridApi.setGridOption('quickFilterText', q);
            }
        });
}
```

Now, your Refresh button in the UI simply calls this global method:
```html
<!-- Inside HTMX content -->
<button onclick="fetchData(true)">Refresh & Reset Grid</button>
```
