# Commerce Demand Intelligence — AI Analytics Engine
**Initiative**: Commerce / AI
**Priority**: Medium
**Status**: 📋 Planning (Deferred)

## 1. Context & Goal

Once archival infrastructure is in place and historical data is flowing through the Commerce harvester pipeline, this plan implements AI-powered analytics:

- **Demand forecasting** — predict stock-out 2 weeks ahead for seasonal outdoor gear
- **Price trend detection** — competitor pricing intelligence across suppliers
- **Supply chain optimization** — lead time estimation from restock patterns
- **AI-powered recommendations** — which products to reorder, when, at what price

### Prerequisites
- ✅ Credential infrastructure (JSONField + Fernet)
- ⬜ Archival infrastructure (Parquet + S3) — see `high_commerce_analytics_engine.md`
- ⬜ Active harvesting via new Django pipeline (stock_hist / price_hist must have data)

**Rationale**: High-value AI integration. The data pipeline must exist first — this plan consumes the output of archival infrastructure.

## 2. Demand Intelligence Models

### 2.1 Stock Velocity
Rate of stock depletion per product/brand → reorder alerts.
- Input: `stock_hist` change events → reconstruct daily stock levels
- Output: depletion rate (units/day), estimated stock-out date
- Trigger: daily cron job

### 2.2 Price Elasticity
Correlate price changes with stock velocity → optimal pricing.
- Input: `price_hist` + `stock_hist` joined by product
- Output: price sensitivity coefficient per category/brand
- Use: inform Horoshop pricing decisions

### 2.3 Seasonal Patterns
Year-over-year demand curves → pre-season inventory planning.
- Input: 12+ months of stock velocity data
- Output: seasonal demand profile per category (e.g., sleeping bags peak in June)
- Use: pre-season ordering recommendations

### 2.4 Supplier Reliability
Restock frequency and lead time → supplier scoring.
- Input: stock_hist recovery patterns (0→N transitions)
- Output: avg lead time, reliability score per dealer

## 3. Technical Architecture

### Router Integration
```python
# LangGraph tool for demand prediction
router_commerce_forecast — queries Parquet archives + hot DB
```

### Dashboard
Commerce admin widgets:
- Stock alert panel (products approaching stock-out)
- Price trend heatmap
- Seasonal prediction charts

## 4. Execution Steps (Embedded ToDo)

### Phase 1: Stock Velocity Calculator
- [ ] **1.1** Create `manage.py analytics velocity` command
- [ ] **1.2** Daily cron job for depletion rate computation
- [ ] **1.3** Alert threshold configuration per dealer/category

### Phase 2: Price Trend Detector
- [ ] **2.1** Price movement detection (>10% change within 7 days)
- [ ] **2.2** Cross-supplier comparison dashboard

### Phase 3: Seasonal Pattern Engine
- [ ] **3.1** Year-over-year demand curve fitting
- [ ] **3.2** Pre-season inventory recommendations

### Phase 4: Router AI Tool
- [ ] **4.1** `router_commerce_forecast` platform tool
- [ ] **4.2** Natural language query interface for demand data

### Phase 5: Commerce Admin Widgets
- [ ] **5.1** Stock alert panel
- [ ] **5.2** Price trend visualization
- [ ] **5.3** Seasonal prediction charts

## 5. Blocked Until
- Archival infrastructure plan is complete
- At least 3 months of harvesting data flowing through the new pipeline
