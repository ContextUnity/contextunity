# Sub-Agent Orchestration System

План для створення системи оркестрації субагентів з механізмом spawn, ізоляції та управління.

## Проблема

**Поточна ситуація:**
- Router має LangGraph graphs, але не може динамічно створювати субагентів
- Worker має BaseAgent registry, але тільки для статичних агентів
- Немає механізму ізоляції для субагентів (tenant_id, session_id, trace_id)
- Немає механізму spawn для автоматичних та динамічних агентів

**Потрібно:**
- Router може створювати субагентів для вирішення задач
- Worker перевіряє та управляє субагентами з власною логікою
- Ізоляція для кожного субагента (tenant_id, session_id, trace_id)
- Spawn механізм для автоматичних та динамічних агентів
- Граф охоплює створення та оркестрацію субагентів

## Архітектура

### Компоненти

```
┌─────────────────────────────────────────────────────────────┐
│                    ContextRouter                            │
│                  (Dispatcher Graph)                         │
├─────────────────────────────────────────────────────────────┤
│  • spawn_subagent() - створює субагента                    │
│  • orchestrate_subagents() - координує субагентів          │
│  • SubAgentRegistry - реєстр активних субагентів          │
└──────────────────────┬──────────────────────────────────────┘
                       │ gRPC / ContextUnit
                       ▼
┌─────────────────────────────────────────────────────────────┐
│                    ContextWorker                            │
│              (Sub-Agent Execution Engine)                  │
├─────────────────────────────────────────────────────────────┤
│  • SubAgentExecutor - виконує субагентів                   │
│  • SubAgentMonitor - моніторить стан субагентів            │
│  • IsolationManager - забезпечує ізоляцію                  │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│                    ContextBrain                             │
│              (Memory & Trace Storage)                       │
├─────────────────────────────────────────────────────────────┤
│  • Episodic Memory - зберігає події субагентів             │
│  • Trace Storage - зберігає trace для кожного субагента    │
└─────────────────────────────────────────────────────────────┘
```

## Sub-Agent Lifecycle

### 1. Spawn (Router)

**Router отримує задачу і вирішує створити субагента:**

```python
# contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py

async def agent_node(state: DispatcherState) -> dict[str, Any]:
    """LLM reasoning node - може створити субагентів."""
    llm = create_llm()
    
    # LLM вирішує що потрібен субагент
    if should_spawn_subagent(state):
        subagent_id = await spawn_subagent(
            parent_agent_id="dispatcher",
            task=state.get("task"),
            tenant_id=state.get("tenant_id"),
            session_id=state.get("session_id"),
            trace_id=state.get("trace_id"),
        )
        
        return {
            "messages": [AIMessage(content=f"Created sub-agent {subagent_id}")],
            "subagent_id": subagent_id,
        }
    
    # ... normal flow
```

**Spawn механізм:**

```python
# contextrouter/src/contextrouter/cortex/subagents/spawner.py

class SubAgentSpawner:
    """Spawns sub-agents for task execution."""
    
    async def spawn_subagent(
        self,
        parent_agent_id: str,
        task: dict,
        tenant_id: str | None = None,
        session_id: str | None = None,
        trace_id: str | None = None,
        agent_type: str = "task_executor",
        config: dict | None = None,
    ) -> str:
        """Spawn a new sub-agent.
        
        Args:
            parent_agent_id: ID of parent agent
            task: Task to execute
            tenant_id: Tenant isolation
            session_id: Session isolation
            trace_id: Trace ID for distributed tracing
            agent_type: Type of agent (task_executor, parallel_worker, etc.)
            config: Agent configuration
        
        Returns:
            Sub-agent ID
        """
        # Generate unique sub-agent ID
        subagent_id = f"{parent_agent_id}:{uuid.uuid4().hex[:8]}"
        
        # Create isolation context
        isolation_context = IsolationContext(
            tenant_id=tenant_id,
            session_id=session_id,
            trace_id=trace_id or generate_trace_id(),
            parent_agent_id=parent_agent_id,
            subagent_id=subagent_id,
        )
        
        # Register sub-agent
        await self._register_subagent(
            subagent_id=subagent_id,
            parent_agent_id=parent_agent_id,
            agent_type=agent_type,
            isolation_context=isolation_context,
            task=task,
            config=config or {},
        )
        
        # Send spawn request to Worker
        await self._send_to_worker(
            subagent_id=subagent_id,
            task=task,
            isolation_context=isolation_context,
        )
        
        return subagent_id
```

### 2. Execution (Worker)

**Worker отримує spawn request і виконує субагента:**

```python
# contextworker/src/contextworker/subagents/executor.py

class SubAgentExecutor:
    """Executes sub-agents with isolation."""
    
    async def execute_subagent(
        self,
        subagent_id: str,
        task: dict,
        isolation_context: IsolationContext,
    ) -> dict:
        """Execute a sub-agent with full isolation.
        
        Args:
            subagent_id: Sub-agent ID
            task: Task to execute
            isolation_context: Isolation context
        
        Returns:
            Execution result
        """
        # Create isolated environment
        isolated_env = await self._create_isolated_environment(isolation_context)
        
        # Get agent type and config
        agent_info = await self._get_agent_info(subagent_id)
        agent_type = agent_info["agent_type"]
        config = agent_info["config"]
        
        # Create agent instance
        agent = await self._create_agent_instance(
            agent_type=agent_type,
            config=config,
            isolation_context=isolation_context,
        )
        
        # Execute agent
        try:
            result = await agent.run(task)
            
            # Store result in Brain (Episodic Memory)
            await self._store_result(
                subagent_id=subagent_id,
                result=result,
                isolation_context=isolation_context,
            )
            
            return result
        except Exception as e:
            # Store error
            await self._store_error(
                subagent_id=subagent_id,
                error=str(e),
                isolation_context=isolation_context,
            )
            raise
        finally:
            # Cleanup isolated environment
            await self._cleanup_isolated_environment(isolated_env)
```

### 3. Isolation

**Ізоляція для кожного субагента:**

```python
# contextworker/src/contextworker/subagents/isolation.py

class IsolationContext:
    """Isolation context for sub-agents."""
    
    tenant_id: str | None
    session_id: str | None
    trace_id: str
    parent_agent_id: str
    subagent_id: str
    
    def __init__(
        self,
        tenant_id: str | None = None,
        session_id: str | None = None,
        trace_id: str | None = None,
        parent_agent_id: str = "",
        subagent_id: str = "",
    ):
        self.tenant_id = tenant_id
        self.session_id = session_id
        self.trace_id = trace_id or generate_trace_id()
        self.parent_agent_id = parent_agent_id
        self.subagent_id = subagent_id
    
    def to_context_unit(self) -> ContextUnit:
        """Convert to ContextUnit for gRPC calls."""
        return ContextUnit(
            payload={},
            provenance=[f"subagent:{self.subagent_id}"],
            security=SecurityScopes(
                read=[f"tenant:{self.tenant_id}:read"] if self.tenant_id else [],
                write=[f"tenant:{self.tenant_id}:write"] if self.tenant_id else [],
            ),
            trace_id=self.trace_id,
        )


class IsolationManager:
    """Manages isolation for sub-agents."""
    
    async def create_isolated_environment(
        self,
        isolation_context: IsolationContext,
    ) -> IsolatedEnvironment:
        """Create isolated environment for sub-agent."""
        # Create isolated Redis connection (session-scoped)
        redis_client = await self._create_isolated_redis(isolation_context)
        
        # Create isolated DB connection (tenant-scoped)
        db_pool = await self._create_isolated_db(isolation_context)
        
        # Create isolated LangGraph checkpoint (session-scoped)
        checkpointer = await self._create_isolated_checkpointer(isolation_context)
        
        return IsolatedEnvironment(
            redis_client=redis_client,
            db_pool=db_pool,
            checkpointer=checkpointer,
            isolation_context=isolation_context,
        )
    
    async def _create_isolated_redis(
        self,
        isolation_context: IsolationContext,
    ) -> Redis:
        """Create isolated Redis connection."""
        # Use session_id for key prefix
        key_prefix = f"{isolation_context.session_id}:"
        return Redis(
            key_prefix=key_prefix,
            # ... connection config
        )
    
    async def _create_isolated_db(
        self,
        isolation_context: IsolationContext,
    ) -> AsyncConnectionPool:
        """Create isolated DB connection."""
        # Use tenant_id for schema isolation
        schema = isolation_context.tenant_id or "public"
        return AsyncConnectionPool(
            dsn=os.getenv("DATABASE_URL"),
            schema=schema,
        )
    
    async def _create_isolated_checkpointer(
        self,
        isolation_context: IsolationContext,
    ) -> RedisCheckpointSaver:
        """Create isolated LangGraph checkpoint."""
        # Use session_id as thread_id
        return RedisCheckpointSaver(
            redis_client=await self._create_isolated_redis(isolation_context),
            thread_id=isolation_context.session_id or isolation_context.subagent_id,
        )
```

### 4. Orchestration (Router)

**Router координує субагентів:**

```python
# contextrouter/src/contextrouter/cortex/subagents/orchestrator.py

class SubAgentOrchestrator:
    """Orchestrates sub-agents."""
    
    async def orchestrate_subagents(
        self,
        parent_agent_id: str,
        tasks: list[dict],
        strategy: str = "parallel",  # parallel, sequential, map_reduce
        tenant_id: str | None = None,
        session_id: str | None = None,
    ) -> dict:
        """Orchestrate multiple sub-agents.
        
        Args:
            parent_agent_id: Parent agent ID
            tasks: List of tasks
            strategy: Orchestration strategy
            tenant_id: Tenant isolation
            session_id: Session isolation
        
        Returns:
            Aggregated results
        """
        trace_id = generate_trace_id()
        
        if strategy == "parallel":
            # Spawn all sub-agents in parallel
            subagent_ids = []
            for task in tasks:
                subagent_id = await self.spawner.spawn_subagent(
                    parent_agent_id=parent_agent_id,
                    task=task,
                    tenant_id=tenant_id,
                    session_id=session_id,
                    trace_id=trace_id,
                )
                subagent_ids.append(subagent_id)
            
            # Wait for all to complete
            results = await self._wait_for_completion(subagent_ids)
            return self._aggregate_results(results)
        
        elif strategy == "sequential":
            # Spawn sub-agents sequentially
            results = []
            for task in tasks:
                subagent_id = await self.spawner.spawn_subagent(
                    parent_agent_id=parent_agent_id,
                    task=task,
                    tenant_id=tenant_id,
                    session_id=session_id,
                    trace_id=trace_id,
                )
                result = await self._wait_for_completion([subagent_id])
                results.append(result[0])
            
            return self._aggregate_results(results)
        
        elif strategy == "map_reduce":
            # Map phase: spawn sub-agents for each task
            subagent_ids = []
            for task in tasks:
                subagent_id = await self.spawner.spawn_subagent(
                    parent_agent_id=parent_agent_id,
                    task=task,
                    tenant_id=tenant_id,
                    session_id=session_id,
                    trace_id=trace_id,
                )
                subagent_ids.append(subagent_id)
            
            # Wait for map phase
            map_results = await self._wait_for_completion(subagent_ids)
            
            # Reduce phase: spawn reducer sub-agent
            reducer_subagent_id = await self.spawner.spawn_subagent(
                parent_agent_id=parent_agent_id,
                task={
                    "type": "reduce",
                    "results": map_results,
                },
                tenant_id=tenant_id,
                session_id=session_id,
                trace_id=trace_id,
            )
            
            # Wait for reducer
            reduce_result = await self._wait_for_completion([reducer_subagent_id])
            return reduce_result[0]
```

### 5. Monitoring (Worker)

**Worker моніторить стан субагентів:**

```python
# contextworker/src/contextworker/subagents/monitor.py

class SubAgentMonitor:
    """Monitors sub-agent execution."""
    
    async def monitor_subagent(
        self,
        subagent_id: str,
        timeout: int = 300,  # 5 minutes
    ) -> dict:
        """Monitor sub-agent execution.
        
        Args:
            subagent_id: Sub-agent ID
            timeout: Timeout in seconds
        
        Returns:
            Status and result
        """
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            status = await self._get_status(subagent_id)
            
            if status == "completed":
                result = await self._get_result(subagent_id)
                return {
                    "status": "completed",
                    "result": result,
                }
            
            elif status == "failed":
                error = await self._get_error(subagent_id)
                return {
                    "status": "failed",
                    "error": error,
                }
            
            elif status == "running":
                # Continue monitoring
                await asyncio.sleep(1)
            
            else:
                return {
                    "status": "unknown",
                    "error": f"Unknown status: {status}",
                }
        
        # Timeout
        await self._cancel_subagent(subagent_id)
        return {
            "status": "timeout",
            "error": "Sub-agent execution timeout",
        }
```

## Graph Integration

### Dispatcher Graph з Sub-Agent Support

```python
# contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py

class DispatcherState(TypedDict):
    """State for dispatcher agent graph."""
    
    messages: Annotated[Sequence[BaseMessage], add_messages]
    session_id: str
    platform: str
    metadata: dict[str, Any]
    iteration: int
    max_iterations: int
    allowed_tools: list[str]
    denied_tools: list[str]
    
    # Sub-agent support
    subagent_id: str | None
    subagent_results: list[dict]
    should_spawn_subagent: bool


async def agent_node(state: DispatcherState) -> dict[str, Any]:
    """LLM reasoning node - може створити субагентів."""
    llm = create_llm()
    
    # Check if should spawn sub-agent
    if state.get("should_spawn_subagent"):
        from contextrouter.cortex.subagents.spawner import SubAgentSpawner
        
        spawner = SubAgentSpawner()
        subagent_id = await spawner.spawn_subagent(
            parent_agent_id="dispatcher",
            task=state.get("task", {}),
            tenant_id=state.get("tenant_id"),
            session_id=state.get("session_id"),
            trace_id=state.get("trace_id"),
        )
        
        return {
            "subagent_id": subagent_id,
            "should_spawn_subagent": False,
        }
    
    # Normal LLM reasoning
    tools = discover_all_tools()
    llm_with_tools = llm.bind_tools(tools)
    
    prompt = ChatPromptTemplate.from_messages(
        [("system", SYSTEM_PROMPT), ("placeholder", "{messages}")]
    )
    
    chain = prompt | llm_with_tools
    response = await chain.ainvoke({"messages": state["messages"]})
    
    return {"messages": [response], "iteration": state["iteration"] + 1}


async def subagent_node(state: DispatcherState) -> dict[str, Any]:
    """Node для очікування результату субагента."""
    subagent_id = state.get("subagent_id")
    
    if not subagent_id:
        return {}
    
    from contextworker.subagents.monitor import SubAgentMonitor
    
    monitor = SubAgentMonitor()
    result = await monitor.monitor_subagent(subagent_id)
    
    return {
        "subagent_results": state.get("subagent_results", []) + [result],
        "subagent_id": None,  # Clear after getting result
    }
```

### Graph Flow з Sub-Agents

```
agent_node
  ├─ should_spawn_subagent? → spawn_subagent → subagent_node
  │                                              │
  │                                              └─ wait_for_result → agent_node
  │
  └─ normal_flow → security → tools → agent_node
```

## Worker Integration

### Sub-Agent Executor в Worker

```python
# contextworker/src/contextworker/service.py

class WorkerService(worker_pb2_grpc.WorkerServiceServicer):
    """gRPC service for Worker."""
    
    async def SpawnSubAgent(self, request, context):
        """Spawn a sub-agent."""
        unit = ContextUnit.from_protobuf(request)
        
        subagent_id = unit.payload.get("subagent_id")
        task = unit.payload.get("task")
        isolation_context = IsolationContext.from_dict(
            unit.payload.get("isolation_context", {})
        )
        
        # Execute sub-agent
        executor = SubAgentExecutor()
        result = await executor.execute_subagent(
            subagent_id=subagent_id,
            task=task,
            isolation_context=isolation_context,
        )
        
        # Return result
        response_unit = ContextUnit(
            payload={"result": result},
            provenance=[f"worker:subagent:{subagent_id}"],
            trace_id=isolation_context.trace_id,
        )
        
        return response_unit.to_protobuf()
    
    async def GetSubAgentStatus(self, request, context):
        """Get sub-agent status."""
        unit = ContextUnit.from_protobuf(request)
        subagent_id = unit.payload.get("subagent_id")
        
        monitor = SubAgentMonitor()
        status = await monitor.get_status(subagent_id)
        
        response_unit = ContextUnit(
            payload={"status": status},
            provenance=[f"worker:monitor:{subagent_id}"],
        )
        
        return response_unit.to_protobuf()
```

## Підсумок

### Як це працює

1. **Router отримує задачу** → вирішує створити субагента
2. **Spawn механізм** → створює субагента з ізоляцією
3. **Worker виконує** → субагент виконується з повною ізоляцією
4. **Моніторинг** → Worker моніторить стан субагента
5. **Результат** → результат повертається в Router

### Ізоляція

- **tenant_id** → DB schema isolation
- **session_id** → Redis key prefix, LangGraph checkpoint
- **trace_id** → Distributed tracing через всі сервіси

### Spawn механізм

- **Автоматичні агенти** → Worker registry (gardener, harvester)
- **Динамічні агенти** → Router spawn для конкретних задач
- **Graph integration** → Dispatcher Graph може створювати субагентів

### Worker перевірка

- **SubAgentExecutor** → виконує субагентів з власною логікою
- **SubAgentMonitor** → моніторить стан субагентів
- **IsolationManager** → забезпечує ізоляцію

### Graph охоплення

- **Dispatcher Graph** → може створювати субагентів
- **Sub-agent node** → очікує результат субагента
- **Orchestration** → координує множинні субагенти
