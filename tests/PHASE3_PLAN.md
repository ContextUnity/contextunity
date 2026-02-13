# Phase 3 Plan: Nice-to-Have Features

## 📋 Overview

**Status**: Ready to start  
**Priority**: Medium (Nice-to-have)  
**Estimated Time**: 1-2 days

---

## Completed Phases

### ✅ Phase 1: Quick Wins (COMPLETED)
1. ✅ Tracing Integration
2. ✅ ContextToken Security
3. ✅ Tool `spawn_subagent`

### ✅ Phase 2: Important Improvements (COMPLETED)
1. ✅ System Prompt Generation
2. ✅ Admin gRPC Service

---

## Phase 3: Nice-to-Have Features

### 3.1 Visualization (Agent Hierarchy) 📊

**Priority**: 3.0  
**Time**: ~4-6 hours  
**Impact**: Improves debugging and system understanding

**What to implement:**
- Agent hierarchy visualization using `provenance` in ContextUnit
- Parent-child agent relationships
- Visual tree/graph representation
- Integration with ContextView dashboard

**Files to create/modify:**
- `contextview/src/dashboard/views/agents.py` - Add hierarchy view
- `contextview/src/templates/dashboard/agent_hierarchy.html` - Visualization template
- Use D3.js or ECharts for visualization

**Implementation:**
```python
# Read from Brain episodic memory
# Build tree from provenance field
# Visualize parent-child relationships
```

---

### 3.2 Tool Discovery через Brain 🔍

**Priority**: 3.0  
**Time**: ~4-6 hours  
**Impact**: Improves dynamic tool discovery

**What to implement:**
- Automatic indexing of new tools in Brain Procedural Memory
- Semantic search for tools based on task description
- Dynamic tool discovery for sub-agents

**Files to create/modify:**
- `contextrouter/modules/tools/__init__.py` - Add Brain indexing
- `contextbrain/src/contextbrain/service/handlers/knowledge.py` - Tool indexing
- Integration with ToolRegistry

**Implementation:**
```python
# When tool is registered:
# 1. Index tool description in Brain Procedural Memory
# 2. Enable semantic search for tools
# 3. Use in SubAgentPromptGenerator for tool discovery
```

---

## Alternative: Critical Features (Higher Priority)

### Option A: Brain gRPC Integration 🔴 CRITICAL

**Why Critical**: Required for ContextToken security model

**What to implement:**
- Complete Brain gRPC service implementation
- ContextToken validation in gRPC handlers
- Replace direct DB access with gRPC calls

**Files:**
- `contextbrain/src/contextbrain/service/brain_service.py`
- `contextrouter/modules/providers/storage/brain.py`

---

### Option B: Matcher Agent 🎯

**Priority**: High  
**Time**: ~1-2 days

**What to implement:**
- Product matching agent
- Vector search + rule matching
- Integration with Commerce

---

## Recommendation

**Start with Phase 3.1 (Visualization)** because:
1. ✅ Builds on completed Phase 2 (Admin Service)
2. ✅ Uses existing Brain data (provenance)
3. ✅ Improves developer experience
4. ✅ Relatively quick to implement

**Then Phase 3.2 (Tool Discovery)** for:
1. ✅ Completes the tool ecosystem
2. ✅ Enhances sub-agent capabilities
3. ✅ Uses existing Brain infrastructure

---

## Implementation Order

1. **Visualization (Agent Hierarchy)** - 4-6 hours
2. **Tool Discovery через Brain** - 4-6 hours

**Total**: ~8-12 hours (1-2 days)

---

## Next Steps

1. Create agent hierarchy view in ContextView
2. Implement provenance tree building
3. Add visualization component
4. Implement tool indexing in Brain
5. Integrate with SubAgentPromptGenerator

---

**Status**: Ready to start Phase 3! 🚀
