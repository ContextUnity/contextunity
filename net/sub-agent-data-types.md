# Sub-Agent Data Types & Brain Integration

Розширення системи sub-agent orchestration для підтримки різних типів даних, streaming, та інтеграції з Brain.

## Проблема

**Поточна ситуація:**
- Sub-agents повертають тільки текстові результати
- Немає запису кожного кроку в Brain
- Немає підтримки streaming, images, video, audio
- Немає локальних обчислень в Worker

**Потрібно:**
- Кожен крок sub-agent має писати в Brain (Episodic Memory)
- Підтримка різних типів даних: text, image, video, audio, streaming
- Локальні обчислення в Worker (якщо моделі онлайн)
- RLM tool інтеграція для локальних обчислень

## Типи даних від Sub-Aгентів

### ContextUnit Modality Support

**ContextUnit вже підтримує:**
```protobuf
enum Modality {
    TEXT = 0;
    AUDIO = 1;
    SPATIAL = 2;
    IMAGE = 3;
}
```

**Розширення для sub-agents:**

```python
# contextrouter/src/contextrouter/cortex/subagents/types.py

from enum import Enum
from typing import Any, Dict, Optional, Union
from dataclasses import dataclass
from contextcore import Modality

class SubAgentDataType(str, Enum):
    """Types of data that sub-agents can produce."""
    
    TEXT = "text"  # Standard LLM response
    STREAMING_TEXT = "streaming_text"  # Streaming LLM response
    IMAGE = "image"  # Image generation/processing
    VIDEO = "video"  # Video generation/processing
    AUDIO = "audio"  # Audio generation/processing (TTS, STT)
    SPATIAL = "spatial"  # 3D/spatial data
    BINARY = "binary"  # Generic binary data
    JSON = "json"  # Structured JSON response
    CODE = "code"  # Generated code
    FILE = "file"  # File path or reference


@dataclass
class SubAgentResult:
    """Result from sub-agent execution."""
    
    subagent_id: str
    status: str  # completed, failed, streaming
    data_type: SubAgentDataType
    data: Union[str, bytes, Dict[str, Any], None]
    
    # For streaming
    stream_url: Optional[str] = None
    stream_token: Optional[str] = None
    
    # For files
    file_path: Optional[str] = None
    file_url: Optional[str] = None
    
    # Metadata
    metadata: Dict[str, Any] = None
    
    # Modality for ContextUnit
    modality: Modality = Modality.TEXT
    
    def to_context_unit(self, isolation_context) -> ContextUnit:
        """Convert to ContextUnit for Brain storage."""
        from contextcore import ContextUnit
        
        payload = {
            "subagent_id": self.subagent_id,
            "status": self.status,
            "data_type": self.data_type.value,
        }
        
        # Add data based on type
        if self.data_type == SubAgentDataType.TEXT:
            payload["text"] = self.data
        elif self.data_type == SubAgentDataType.JSON:
            payload["json"] = self.data
        elif self.data_type == SubAgentDataType.IMAGE:
            payload["image_url"] = self.file_url or self.file_path
        elif self.data_type == SubAgentDataType.AUDIO:
            payload["audio_url"] = self.file_url or self.file_path
        elif self.data_type == SubAgentDataType.VIDEO:
            payload["video_url"] = self.file_url or self.file_path
        elif self.data_type == SubAgentDataType.STREAMING_TEXT:
            payload["stream_url"] = self.stream_url
            payload["stream_token"] = self.stream_token
        
        if self.metadata:
            payload["metadata"] = self.metadata
        
        return ContextUnit(
            payload=payload,
            modality=self.modality,
            provenance=[f"subagent:{self.subagent_id}"],
            trace_id=isolation_context.trace_id,
        )
```

## Запис кожного кроку в Brain

### Episodic Memory Integration

**Кожен крок sub-agent записується в Brain:**

```python
# contextworker/src/contextworker/subagents/brain_integration.py

from contextbrain import BrainClient
from contextcore import ContextUnit

class BrainIntegration:
    """Integration with Brain for episodic memory."""
    
    def __init__(self):
        self.brain_client = BrainClient(
            endpoint="brain.contextunity.ts.net:50051",
        )
    
    async def record_subagent_step(
        self,
        subagent_id: str,
        step_name: str,
        result: SubAgentResult,
        isolation_context: IsolationContext,
        parent_step_id: Optional[str] = None,
    ) -> str:
        """Record a sub-agent step in Brain episodic memory.
        
        Args:
            subagent_id: Sub-agent ID
            step_name: Name of the step
            result: Result from sub-agent
            isolation_context: Isolation context
            parent_step_id: Optional parent step ID
        
        Returns:
            Episode ID
        """
        import uuid
        
        episode_id = str(uuid.uuid4())
        
        # Convert result to ContextUnit
        unit = result.to_context_unit(isolation_context)
        
        # Add step metadata
        unit.payload["step_name"] = step_name
        unit.payload["parent_step_id"] = parent_step_id
        
        # Create episode content
        content = self._format_episode_content(step_name, result)
        
        # Store in Brain
        await self.brain_client.add_episode(
            id=episode_id,
            user_id=isolation_context.subagent_id,  # Use subagent_id as user_id
            tenant_id=isolation_context.tenant_id or "default",
            session_id=isolation_context.session_id,
            content=content,
            metadata={
                "subagent_id": subagent_id,
                "step_name": step_name,
                "data_type": result.data_type.value,
                "status": result.status,
                "parent_step_id": parent_step_id,
            },
        )
        
        return episode_id
    
    def _format_episode_content(self, step_name: str, result: SubAgentResult) -> str:
        """Format episode content for Brain."""
        if result.data_type == SubAgentDataType.TEXT:
            return f"[{step_name}] {result.data}"
        elif result.data_type == SubAgentDataType.JSON:
            import json
            return f"[{step_name}] {json.dumps(result.data, indent=2)}"
        elif result.data_type == SubAgentDataType.IMAGE:
            return f"[{step_name}] Generated image: {result.file_url or result.file_path}"
        elif result.data_type == SubAgentDataType.AUDIO:
            return f"[{step_name}] Generated audio: {result.file_url or result.file_path}"
        elif result.data_type == SubAgentDataType.VIDEO:
            return f"[{step_name}] Generated video: {result.file_url or result.file_path}"
        elif result.data_type == SubAgentDataType.STREAMING_TEXT:
            return f"[{step_name}] Streaming response: {result.stream_url}"
        else:
            return f"[{step_name}] {result.status}"
```

### Integration в SubAgentExecutor

```python
# contextworker/src/contextworker/subagents/executor.py

class SubAgentExecutor:
    """Executes sub-agents with isolation and Brain integration."""
    
    def __init__(self):
        self.isolation_manager = IsolationManager()
        self.brain_integration = BrainIntegration()
        self._agent_registry: Dict[str, Any] = {}
    
    async def execute_subagent(
        self,
        subagent_id: str,
        task: Dict[str, Any],
        agent_type: str,
        isolation_context: IsolationContext,
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Execute a sub-agent with full isolation and Brain recording."""
        
        # Record start step
        start_episode_id = await self.brain_integration.record_subagent_step(
            subagent_id=subagent_id,
            step_name="start",
            result=SubAgentResult(
                subagent_id=subagent_id,
                status="running",
                data_type=SubAgentDataType.TEXT,
                data=f"Starting sub-agent {subagent_id}",
            ),
            isolation_context=isolation_context,
        )
        
        isolated_env = await self.isolation_manager.create_isolated_environment(
            isolation_context
        )
        
        try:
            # Get agent instance
            agent = await self._get_agent_instance(
                agent_type=agent_type,
                config=config,
                isolation_context=isolation_context,
                isolated_env=isolated_env,
            )
            
            # Execute agent (with step recording)
            result = await self._execute_with_recording(
                agent=agent,
                task=task,
                subagent_id=subagent_id,
                isolation_context=isolation_context,
                parent_step_id=start_episode_id,
            )
            
            # Record completion step
            await self.brain_integration.record_subagent_step(
                subagent_id=subagent_id,
                step_name="complete",
                result=result,
                isolation_context=isolation_context,
                parent_step_id=start_episode_id,
            )
            
            return {
                "status": "completed",
                "result": result.to_dict(),
                "subagent_id": subagent_id,
            }
        
        except Exception as e:
            # Record error step
            await self.brain_integration.record_subagent_step(
                subagent_id=subagent_id,
                step_name="error",
                result=SubAgentResult(
                    subagent_id=subagent_id,
                    status="failed",
                    data_type=SubAgentDataType.TEXT,
                    data=str(e),
                ),
                isolation_context=isolation_context,
                parent_step_id=start_episode_id,
            )
            
            raise
        
        finally:
            await self.isolation_manager.cleanup_isolated_environment(isolated_env)
    
    async def _execute_with_recording(
        self,
        agent: Any,
        task: Dict[str, Any],
        subagent_id: str,
        isolation_context: IsolationContext,
        parent_step_id: str,
    ) -> SubAgentResult:
        """Execute agent with step-by-step recording."""
        
        # If agent supports step recording, use it
        if hasattr(agent, "run_with_recording"):
            return await agent.run_with_recording(
                task=task,
                record_step=lambda step_name, result: self.brain_integration.record_subagent_step(
                    subagent_id=subagent_id,
                    step_name=step_name,
                    result=result,
                    isolation_context=isolation_context,
                    parent_step_id=parent_step_id,
                ),
            )
        
        # Otherwise, execute normally
        result_data = await agent.run(task)
        
        return SubAgentResult(
            subagent_id=subagent_id,
            status="completed",
            data_type=SubAgentDataType.TEXT,
            data=result_data,
        )
```

## Streaming Support

### Streaming для Sub-Aгентів

```python
# contextworker/src/contextworker/subagents/streaming.py

class StreamingSubAgent:
    """Sub-agent with streaming support."""
    
    async def run_streaming(
        self,
        task: Dict[str, Any],
        isolation_context: IsolationContext,
    ) -> AsyncIterator[SubAgentResult]:
        """Run sub-agent with streaming output."""
        
        # Create streaming endpoint
        stream_token = generate_stream_token()
        stream_url = f"ws://worker.contextunity.ts.net/stream/{stream_token}"
        
        # Start streaming task
        async def stream_generator():
            async for chunk in self._generate_stream(task):
                yield SubAgentResult(
                    subagent_id=isolation_context.subagent_id,
                    status="streaming",
                    data_type=SubAgentDataType.STREAMING_TEXT,
                    data=chunk,
                    stream_url=stream_url,
                    stream_token=stream_token,
                )
        
        return stream_generator()
```

## Локальні обчислення в Worker

### Local Model Detection

```python
# contextworker/src/contextworker/subagents/local_compute.py

class LocalComputeManager:
    """Manages local computation resources in Worker."""
    
    def __init__(self):
        self._available_models: Dict[str, bool] = {}
        self._model_clients: Dict[str, Any] = {}
    
    async def check_local_models(self) -> Dict[str, bool]:
        """Check which local models are available."""
        models = {
            "local/llama3.2": await self._check_ollama("llama3.2"),
            "local-vllm/llama": await self._check_vllm(),
            "rlm/gpt-5-mini": await self._check_rlm(),
        }
        
        self._available_models.update(models)
        return models
    
    async def _check_ollama(self, model_name: str) -> bool:
        """Check if Ollama model is available."""
        try:
            import httpx
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    "http://localhost:11434/api/tags",
                    timeout=2.0,
                )
                if response.status_code == 200:
                    models = response.json().get("models", [])
                    return any(m.get("name", "").startswith(model_name) for m in models)
        except Exception:
            pass
        return False
    
    async def _check_vllm(self) -> bool:
        """Check if vLLM server is available."""
        try:
            import httpx
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    "http://localhost:8000/health",
                    timeout=2.0,
                )
                return response.status_code == 200
        except Exception:
            pass
        return False
    
    async def _check_rlm(self) -> bool:
        """Check if RLM is available."""
        try:
            from rlm import RLM
            return True
        except ImportError:
            return False
    
    async def get_local_model(
        self,
        model_key: str,
        config: Dict[str, Any],
    ) -> Any:
        """Get local model instance if available."""
        if not self._available_models.get(model_key, False):
            raise ValueError(f"Local model {model_key} not available")
        
        if model_key not in self._model_clients:
            if model_key.startswith("local/"):
                from contextrouter.modules.models import model_registry
                self._model_clients[model_key] = model_registry.create_llm(
                    model_key,
                    config=config,
                )
            elif model_key.startswith("rlm/"):
                from contextrouter.modules.models import model_registry
                self._model_clients[model_key] = model_registry.create_llm(
                    model_key,
                    config=config,
                    environment="local",  # Use local RLM environment
                )
        
        return self._model_clients[model_key]
```

### RLM Tool Integration

```python
# contextworker/src/contextworker/subagents/rlm_tool.py

class RLMSubAgent:
    """Sub-agent using RLM for local computation."""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self._rlm_model = None
    
    async def _get_rlm_model(self):
        """Get RLM model instance."""
        if self._rlm_model is None:
            from contextrouter.modules.models import model_registry
            
            # Check if RLM is available locally
            local_compute = LocalComputeManager()
            if await local_compute._check_rlm():
                self._rlm_model = await local_compute.get_local_model(
                    "rlm/gpt-5-mini",
                    config=self.config,
                )
            else:
                # Fallback to remote
                self._rlm_model = model_registry.create_llm(
                    "rlm/gpt-5-mini",
                    config=self.config,
                    environment="docker",  # Use Docker environment
                )
        
        return self._rlm_model
    
    async def run(self, task: Dict[str, Any]) -> SubAgentResult:
        """Run RLM sub-agent."""
        rlm_model = await self._get_rlm_model()
        
        # Prepare RLM context
        rlm_context = task.get("rlm_context", {})
        
        # Execute RLM
        response = await rlm_model.generate(
            system=task.get("system", ""),
            parts=[TextPart(text=task.get("prompt", ""))],
            **rlm_context,
        )
        
        return SubAgentResult(
            subagent_id=task.get("subagent_id", ""),
            status="completed",
            data_type=SubAgentDataType.TEXT,
            data=response.text,
            metadata={
                "rlm_environment": "local" if await LocalComputeManager()._check_rlm() else "docker",
            },
        )
```

## Підсумок

### Типи даних

- **TEXT**: Стандартна LLM відповідь
- **STREAMING_TEXT**: Streaming LLM відповідь
- **IMAGE**: Генерація/обробка зображень
- **VIDEO**: Генерація/обробка відео
- **AUDIO**: Генерація/обробка аудіо (TTS, STT)
- **SPATIAL**: 3D/spatial дані
- **JSON**: Структурована JSON відповідь
- **CODE**: Згенерований код
- **FILE**: Файл або посилання на файл

### Запис в Brain

- **Кожен крок** записується в Episodic Memory
- **Step-by-step recording** для складних агентів
- **Metadata** зберігається для кожного кроку
- **Parent-child relationships** для tracking workflow

### Streaming

- **WebSocket endpoints** для streaming
- **Stream tokens** для безпеки
- **AsyncIterator** для streaming results

### Локальні обчислення

- **Auto-detection** доступних локальних моделей
- **Fallback** до remote якщо локальні недоступні
- **RLM integration** для локальних обчислень
- **Model caching** для ефективності
