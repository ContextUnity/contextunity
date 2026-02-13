# Worker як Tool Router - Детальна Реалізація

Детальний план розширення Worker для підтримки різних середовищ виконання: Temporal, Docker, k3s, Pulumi.

## Поточна архітектура Worker

### Зараз Worker працює тільки з Temporal

```python
# contextworker/src/contextworker/core/worker.py

async def run_workers(
    modules: Optional[List[str]] = None,
    temporal_host: str = None,
) -> None:
    """Run Temporal workers for specified modules."""
    
    # Підключення до Temporal
    client = await get_temporal_client(temporal_host)
    
    # Створення Temporal workers
    workers = []
    for queue, queue_modules in queues.items():
        worker = await create_worker(client, queue, workflows, activities)
        workers.append(worker)
    
    # Запуск Temporal workers
    await asyncio.gather(*[w.run() for w in workers])
```

## Розширення Worker для підтримки різних середовищ

### Архітектура розширення

```
┌─────────────────────────────────────────────────────────────┐
│                    ContextWorker                           │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────────────────────────────────────────────────┐  │
│  │         Execution Environment Layer                 │  │
│  ├─────────────────────────────────────────────────────┤  │
│  │                                                      │  │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────┐ │  │
│  │  │   Temporal   │  │    Docker    │  │   k3s    │ │  │
│  │  │   Executor   │  │   Executor   │  │ Executor │ │  │
│  │  └──────┬───────┘  └──────┬───────┘  └────┬─────┘ │  │
│  │         │                  │               │       │  │
│  │         └──────────────────┴───────────────┘       │  │
│  │                                                      │  │
│  │  ┌──────────────────────────────────────────────┐  │  │
│  │  │         Pulumi Executor                      │  │  │
│  │  └──────────────────────────────────────────────┘  │  │
│  └─────────────────────────────────────────────────────┘  │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐  │
│  │         gRPC Service Layer                          │  │
│  ├─────────────────────────────────────────────────────┤  │
│  │  - WorkerService (Temporal workflows)              │  │
│  │  - ExecutionService (Docker/k3s/Pulumi)           │  │
│  │  - ToolRegistryService (Tool registration)        │  │
│  └─────────────────────────────────────────────────────┘  │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## Реалізація Execution Environments

### 1. Docker Executor

```python
# contextworker/src/contextworker/environments/docker.py

import asyncio
import docker
import logging
from typing import Optional, Dict, Any
from contextcore import ContextUnit

logger = logging.getLogger(__name__)


class DockerExecutor:
    """Executor for running code in Docker containers."""
    
    def __init__(self):
        self.client = docker.from_env()
    
    async def execute(
        self,
        code: str,
        image: str = "python:3.11",
        timeout: int = 30,
        environment: Optional[Dict[str, str]] = None,
        volumes: Optional[Dict[str, Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        """Execute code in Docker container.
        
        Args:
            code: Code to execute
            image: Docker image to use
            timeout: Execution timeout in seconds
            environment: Environment variables
            volumes: Volume mounts
        
        Returns:
            Execution result with stdout, stderr, exit_code
        """
        try:
            # Створення контейнера
            container = self.client.containers.run(
                image=image,
                command=["python", "-c", code],
                detach=True,
                environment=environment or {},
                volumes=volumes or {},
                remove=True,  # Автоматично видаляти після виконання
            )
            
            # Очікування завершення з timeout
            try:
                result = container.wait(timeout=timeout)
                exit_code = result.get("StatusCode", 1)
            except Exception as e:
                logger.error(f"Docker execution timeout: {e}")
                container.kill()
                exit_code = 1
            
            # Отримання логів
            stdout = container.logs(stdout=True, stderr=False).decode("utf-8")
            stderr = container.logs(stdout=False, stderr=True).decode("utf-8")
            
            return {
                "stdout": stdout,
                "stderr": stderr,
                "exit_code": exit_code,
                "container_id": container.id,
            }
            
        except Exception as e:
            logger.error(f"Docker execution failed: {e}")
            return {
                "stdout": "",
                "stderr": str(e),
                "exit_code": 1,
            }
    
    async def execute_file(
        self,
        file_path: str,
        image: str = "python:3.11",
        timeout: int = 30,
    ) -> Dict[str, Any]:
        """Execute Python file in Docker container."""
        
        # Читання файлу
        with open(file_path, "r") as f:
            code = f.read()
        
        # Монтування файлу як volume
        volumes = {
            file_path: {"bind": "/app/script.py", "mode": "ro"}
        }
        
        # Виконання файлу
        container = self.client.containers.run(
            image=image,
            command=["python", "/app/script.py"],
            detach=True,
            volumes=volumes,
            remove=True,
        )
        
        result = container.wait(timeout=timeout)
        stdout = container.logs(stdout=True, stderr=False).decode("utf-8")
        stderr = container.logs(stdout=False, stderr=True).decode("utf-8")
        
        return {
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": result.get("StatusCode", 1),
        }
```

### 2. k3s Executor

```python
# contextworker/src/contextworker/environments/k3s.py

import asyncio
import logging
from typing import Optional, Dict, Any
from kubernetes import client, config
from kubernetes.client.rest import ApiException

logger = logging.getLogger(__name__)


class K3sExecutor:
    """Executor for running code in k3s pods."""
    
    def __init__(self, namespace: str = "default"):
        # Завантаження k3s конфігурації
        try:
            config.load_incluster_config()  # В кластері
        except:
            config.load_kube_config()  # Локально
        
        self.core_v1 = client.CoreV1Api()
        self.batch_v1 = client.BatchV1Api()
        self.namespace = namespace
    
    async def execute(
        self,
        code: str,
        image: str = "python:3.11",
        namespace: Optional[str] = None,
        timeout: int = 300,
    ) -> Dict[str, Any]:
        """Execute code in k3s pod.
        
        Args:
            code: Code to execute
            image: Container image
            namespace: k3s namespace (default: self.namespace)
            timeout: Execution timeout in seconds
        
        Returns:
            Execution result
        """
        namespace = namespace or self.namespace
        
        # Створення Job для виконання коду
        job_name = f"code-exec-{asyncio.get_event_loop().time()}"
        
        job = client.V1Job(
            metadata=client.V1ObjectMeta(name=job_name, namespace=namespace),
            spec=client.V1JobSpec(
                template=client.V1PodTemplateSpec(
                    metadata=client.V1ObjectMeta(name=job_name),
                    spec=client.V1PodSpec(
                        containers=[
                            client.V1Container(
                                name="executor",
                                image=image,
                                command=["python", "-c", code],
                                resources=client.V1ResourceRequirements(
                                    requests={"cpu": "100m", "memory": "128Mi"},
                                    limits={"cpu": "500m", "memory": "512Mi"},
                                ),
                            )
                        ],
                        restart_policy="Never",
                    ),
                ),
                backoff_limit=0,  # Не повторювати при помилці
            ),
        )
        
        try:
            # Створення Job
            self.batch_v1.create_namespaced_job(namespace=namespace, body=job)
            
            # Очікування завершення
            await self._wait_for_job_completion(job_name, namespace, timeout)
            
            # Отримання логів
            logs = self.core_v1.read_namespaced_pod_log(
                name=f"{job_name}-pod",
                namespace=namespace,
            )
            
            # Видалення Job
            self.batch_v1.delete_namespaced_job(
                name=job_name,
                namespace=namespace,
                propagation_policy="Background",
            )
            
            return {
                "stdout": logs,
                "stderr": "",
                "exit_code": 0,
            }
            
        except ApiException as e:
            logger.error(f"k3s execution failed: {e}")
            return {
                "stdout": "",
                "stderr": str(e),
                "exit_code": 1,
            }
    
    async def _wait_for_job_completion(
        self,
        job_name: str,
        namespace: str,
        timeout: int,
    ):
        """Wait for Job to complete."""
        import time
        
        start_time = time.time()
        while time.time() - start_time < timeout:
            job = self.batch_v1.read_namespaced_job(
                name=job_name,
                namespace=namespace,
            )
            
            if job.status.succeeded:
                return
            elif job.status.failed:
                raise Exception("Job failed")
            
            await asyncio.sleep(1)
        
        raise TimeoutError(f"Job {job_name} timed out")
```

### 3. Pulumi Executor

```python
# contextworker/src/contextworker/environments/pulumi.py

import asyncio
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


class PulumiExecutor:
    """Executor for deploying infrastructure via Pulumi."""
    
    async def deploy(
        self,
        stack_name: str,
        program_path: str,
        config: Optional[Dict[str, str]] = None,
        project_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Deploy infrastructure via Pulumi.
        
        Args:
            stack_name: Pulumi stack name
            program_path: Path to Pulumi program
            config: Stack configuration
            project_name: Pulumi project name
        
        Returns:
            Deployment result
        """
        try:
            # Створення тимчасової директорії для Pulumi проекту
            with tempfile.TemporaryDirectory() as tmpdir:
                work_dir = Path(tmpdir)
                
                # Копіювання програми
                program_file = work_dir / "__main__.py"
                with open(program_path, "r") as f:
                    program_file.write_text(f.read())
                
                # Ініціалізація Pulumi проекту
                await self._run_command(
                    ["pulumi", "new", "python", "--yes", "--name", project_name or "deploy"],
                    cwd=work_dir,
                )
                
                # Налаштування конфігурації
                if config:
                    for key, value in config.items():
                        await self._run_command(
                            ["pulumi", "config", "set", key, value],
                            cwd=work_dir,
                        )
                
                # Створення/вибір stack
                await self._run_command(
                    ["pulumi", "stack", "init", stack_name],
                    cwd=work_dir,
                )
                
                # Деплой
                result = await self._run_command(
                    ["pulumi", "up", "--yes"],
                    cwd=work_dir,
                )
                
                return {
                    "success": True,
                    "output": result.stdout,
                    "stack_name": stack_name,
                }
                
        except Exception as e:
            logger.error(f"Pulumi deployment failed: {e}")
            return {
                "success": False,
                "error": str(e),
            }
    
    async def _run_command(
        self,
        cmd: list[str],
        cwd: Optional[Path] = None,
    ) -> subprocess.CompletedProcess:
        """Run command asynchronously."""
        process = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(cwd) if cwd else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        
        stdout, stderr = await process.communicate()
        
        if process.returncode != 0:
            raise Exception(f"Command failed: {stderr.decode()}")
        
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=process.returncode,
            stdout=stdout.decode(),
            stderr=stderr.decode(),
        )
```

## gRPC Service для Execution Environments

### Execution Service

```python
# contextworker/src/contextworker/service/execution_service.py

import grpc
import logging
from contextcore import ContextUnit, execution_pb2_grpc, execution_pb2
from contextworker.environments.docker import DockerExecutor
from contextworker.environments.k3s import K3sExecutor
from contextworker.environments.pulumi import PulumiExecutor

logger = logging.getLogger(__name__)


class ExecutionService(execution_pb2_grpc.ExecutionServiceServicer):
    """gRPC service for code execution in different environments."""
    
    def __init__(self):
        self.docker_executor = DockerExecutor()
        self.k3s_executor = K3sExecutor()
        self.pulumi_executor = PulumiExecutor()
    
    async def ExecuteCode(self, request, context):
        """Execute code in specified environment."""
        unit = ContextUnit.from_protobuf(request)
        
        environment = unit.payload.get("environment", "docker")
        code = unit.payload.get("code")
        image = unit.payload.get("image", "python:3.11")
        timeout = unit.payload.get("timeout", 30)
        
        if environment == "docker":
            result = await self.docker_executor.execute(
                code=code,
                image=image,
                timeout=timeout,
            )
        elif environment == "k3s":
            result = await self.k3s_executor.execute(
                code=code,
                image=image,
                timeout=timeout,
            )
        else:
            raise ValueError(f"Unknown environment: {environment}")
        
        # Повернення результату через ContextUnit
        response_unit = ContextUnit(
            payload=result,
            provenance=["worker:execute"],
        )
        
        return response_unit.to_protobuf()
    
    async def DeployInfrastructure(self, request, context):
        """Deploy infrastructure via Pulumi."""
        unit = ContextUnit.from_protobuf(request)
        
        stack_name = unit.payload.get("stack_name")
        program_path = unit.payload.get("program_path")
        config = unit.payload.get("config", {})
        
        result = await self.pulumi_executor.deploy(
            stack_name=stack_name,
            program_path=program_path,
            config=config,
        )
        
        response_unit = ContextUnit(
            payload=result,
            provenance=["worker:deploy"],
        )
        
        return response_unit.to_protobuf()
```

## Tool Registration для Router

### Tool Registry Service

```python
# contextworker/src/contextworker/service/tool_registry.py

import grpc
import logging
from contextcore import tool_registry_pb2_grpc, tool_registry_pb2

logger = logging.getLogger(__name__)


class WorkerToolRegistryService(tool_registry_pb2_grpc.ToolRegistryServiceServicer):
    """Сервіс реєстрації тулзів від Worker."""
    
    async def ListTools(self, request, context):
        """Повертає список тулзів від Worker."""
        
        tools = [
            tool_registry_pb2.ToolInfo(
                name="execute_in_docker",
                description="Execute code in Docker container",
                input_schema='''{
                    "type": "object",
                    "properties": {
                        "code": {"type": "string"},
                        "image": {"type": "string", "default": "python:3.11"},
                        "timeout": {"type": "integer", "default": 30}
                    },
                    "required": ["code"]
                }''',
                capabilities=["execution", "docker"],
            ),
            tool_registry_pb2.ToolInfo(
                name="execute_in_k3s",
                description="Execute code in k3s pod",
                input_schema='''{
                    "type": "object",
                    "properties": {
                        "code": {"type": "string"},
                        "image": {"type": "string", "default": "python:3.11"},
                        "namespace": {"type": "string", "default": "default"}
                    },
                    "required": ["code"]
                }''',
                capabilities=["execution", "k3s"],
            ),
            tool_registry_pb2.ToolInfo(
                name="run_temporal_workflow",
                description="Run Temporal workflow",
                input_schema='''{
                    "type": "object",
                    "properties": {
                        "workflow_type": {"type": "string"},
                        "payload": {"type": "object"}
                    },
                    "required": ["workflow_type"]
                }''',
                capabilities=["workflow", "temporal"],
            ),
            tool_registry_pb2.ToolInfo(
                name="deploy_via_pulumi",
                description="Deploy infrastructure via Pulumi",
                input_schema='''{
                    "type": "object",
                    "properties": {
                        "stack_name": {"type": "string"},
                        "program_path": {"type": "string"},
                        "config": {"type": "object"}
                    },
                    "required": ["stack_name", "program_path"]
                }''',
                capabilities=["deployment", "pulumi"],
            ),
        ]
        
        return tool_registry_pb2.ListToolsResponse(tools=tools)
```

## Інтеграція з Router через Tools

### LangChain Tools для Worker

```python
# contextworker/src/contextworker/tools/execution.py

from langchain_core.tools import tool
from contextrouter.modules.tools import register_tool
from contextworker.environments.docker import DockerExecutor
from contextworker.environments.k3s import K3sExecutor
from contextworker.environments.pulumi import PulumiExecutor

docker_executor = DockerExecutor()
k3s_executor = K3sExecutor()
pulumi_executor = PulumiExecutor()


@tool
async def execute_in_docker(
    code: str,
    image: str = "python:3.11",
    timeout: int = 30,
) -> dict:
    """Execute code in Docker container.
    
    Args:
        code: Code to execute
        image: Docker image to use
        timeout: Execution timeout in seconds
    
    Returns:
        Execution result with stdout, stderr, exit_code
    """
    return await docker_executor.execute(
        code=code,
        image=image,
        timeout=timeout,
    )


@tool
async def execute_in_k3s(
    code: str,
    image: str = "python:3.11",
    namespace: str = "default",
) -> dict:
    """Execute code in k3s pod.
    
    Args:
        code: Code to execute
        image: Container image
        namespace: k3s namespace
    
    Returns:
        Execution result
    """
    return await k3s_executor.execute(
        code=code,
        image=image,
        namespace=namespace,
    )


@tool
async def deploy_via_pulumi(
    stack_name: str,
    program_path: str,
    config: dict = None,
) -> dict:
    """Deploy infrastructure via Pulumi.
    
    Args:
        stack_name: Pulumi stack name
        program_path: Path to Pulumi program
        config: Stack configuration
    
    Returns:
        Deployment result
    """
    return await pulumi_executor.deploy(
        stack_name=stack_name,
        program_path=program_path,
        config=config or {},
    )


# Реєстрація тулзів при імпорті модуля
register_tool(execute_in_docker)
register_tool(execute_in_k3s)
register_tool(deploy_via_pulumi)
```

## Конфігурація Worker

### Worker Config

```python
# contextworker/src/contextworker/config.py

from pydantic import BaseSettings
from typing import Optional


class WorkerConfig(BaseSettings):
    """Configuration for ContextWorker."""
    
    # Temporal
    temporal_host: str = "localhost:7233"
    worker_task_queue: str = "default"
    worker_max_concurrent: int = 10
    
    # Docker
    docker_enabled: bool = True
    docker_default_image: str = "python:3.11"
    docker_timeout: int = 30
    
    # k3s
    k3s_enabled: bool = True
    k3s_namespace: str = "default"
    k3s_default_image: str = "python:3.11"
    
    # Pulumi
    pulumi_enabled: bool = True
    pulumi_state_backend: Optional[str] = None
    
    # gRPC
    grpc_port: int = 50054
    grpc_host: str = "0.0.0.0"
    
    class Config:
        env_prefix = "WORKER_"
```

## Запуск Worker з усіма середовищами

### Main Entry Point

```python
# contextworker/src/contextworker/__main__.py

import asyncio
import grpc
import logging
from contextworker.config import WorkerConfig
from contextworker.core.worker import run_workers
from contextworker.service.execution_service import ExecutionService
from contextworker.service.tool_registry import WorkerToolRegistryService
from contextcore import execution_pb2_grpc, tool_registry_pb2_grpc

logger = logging.getLogger(__name__)


async def serve_grpc(config: WorkerConfig):
    """Start gRPC server for execution services."""
    server = grpc.aio.server()
    
    # Execution Service
    execution_pb2_grpc.add_ExecutionServiceServicer_to_server(
        ExecutionService(), server
    )
    
    # Tool Registry Service
    tool_registry_pb2_grpc.add_ToolRegistryServiceServicer_to_server(
        WorkerToolRegistryService(), server
    )
    
    # Worker Service (Temporal)
    from contextworker.service import WorkerService
    from contextcore import worker_pb2_grpc
    
    worker_pb2_grpc.add_WorkerServiceServicer_to_server(
        WorkerService(), server
    )
    
    server.add_insecure_port(f"{config.grpc_host}:{config.grpc_port}")
    
    logger.info(f"Worker gRPC server starting on {config.grpc_host}:{config.grpc_port}")
    await server.start()
    await server.wait_for_termination()


async def main():
    """Main entry point."""
    config = WorkerConfig()
    
    # Запуск Temporal workers
    temporal_task = asyncio.create_task(
        run_workers(temporal_host=config.temporal_host)
    )
    
    # Запуск gRPC server
    grpc_task = asyncio.create_task(serve_grpc(config))
    
    # Очікування завершення
    await asyncio.gather(temporal_task, grpc_task)


if __name__ == "__main__":
    asyncio.run(main())
```

## Docker Compose для Worker

```yaml
# contextworker/docker-compose.yml

version: '3.8'

services:
  worker:
    build:
      context: .
      dockerfile: Dockerfile
    environment:
      - TEMPORAL_HOST=temporal:7233
      - WORKER_GRPC_PORT=50054
      - WORKER_DOCKER_ENABLED=true
      - WORKER_K3S_ENABLED=true
      - WORKER_PULUMI_ENABLED=true
    volumes:
      # Docker socket для виконання контейнерів
      - /var/run/docker.sock:/var/run/docker.sock
      # k3s config для виконання в кластері
      - ~/.kube/config:/root/.kube/config:ro
    ports:
      - "50054:50054"  # gRPC
    depends_on:
      - temporal
    networks:
      - contextunity

  temporal:
    image: temporalio/auto-setup:latest
    environment:
      - DB=postgresql
      - DB_PORT=5432
      - POSTGRES_USER=temporal
      - POSTGRES_PWD=temporal
      - POSTGRES_SEEDS=postgresql
    ports:
      - "7233:7233"
    networks:
      - contextunity
```

## k8s Deployment для Worker

```yaml
# k8s/deployments/worker.yaml

apiVersion: apps/v1
kind: Deployment
metadata:
  name: contextworker
  namespace: contextunity-prod
spec:
  replicas: 3
  template:
    spec:
      containers:
      - name: worker
        image: contextunity/worker:v1.0.5
        env:
        - name: TEMPORAL_HOST
          value: "temporal.contextunity.ts.net:7233"
        - name: WORKER_GRPC_PORT
          value: "50054"
        - name: WORKER_DOCKER_ENABLED
          value: "true"
        - name: WORKER_K3S_ENABLED
          value: "true"
        - name: WORKER_PULUMI_ENABLED
          value: "true"
        volumeMounts:
        # Docker socket для виконання контейнерів
        - name: docker-sock
          mountPath: /var/run/docker.sock
        # k3s config (вже в кластері)
        - name: kube-config
          mountPath: /root/.kube/config
          readOnly: true
      volumes:
      - name: docker-sock
        hostPath:
          path: /var/run/docker.sock
      - name: kube-config
        configMap:
          name: kube-config
      serviceAccountName: worker-executor
---
apiVersion: v1
kind: Service
metadata:
  name: contextworker
  namespace: contextunity-prod
spec:
  selector:
    app: contextworker
  ports:
  - port: 50054
    targetPort: 50054
    name: grpc
  type: ClusterIP
```

## ServiceAccount для Worker в k3s

```yaml
# k8s/rbac/worker-serviceaccount.yaml

apiVersion: v1
kind: ServiceAccount
metadata:
  name: worker-executor
  namespace: contextunity-prod
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: worker-executor
  namespace: contextunity-prod
rules:
- apiGroups: [""]
  resources: ["pods", "pods/log"]
  verbs: ["create", "get", "list", "watch", "delete"]
- apiGroups: ["batch"]
  resources: ["jobs"]
  verbs: ["create", "get", "list", "watch", "delete"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: worker-executor
  namespace: contextunity-prod
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: Role
  name: worker-executor
subjects:
- kind: ServiceAccount
  name: worker-executor
  namespace: contextunity-prod
```

## Pulumi деплой Worker

```python
# contextworkshop/cicd/proxmox-k8s/modules/infrastructure.py

def deploy_contextworker(
    k8s_provider,
    tailscale_config,
    environment: str,
    version: str,
):
    """Деплой ContextWorker з підтримкою всіх середовищ."""
    
    # Image tag залежить від середовища
    if environment == "dev":
        image_tag = "dev-latest"
    else:
        image_tag = version
    
    deployment = k8s.apps.v1.Deployment(
        f"contextworker-{environment}",
        metadata={
            "namespace": f"contextunity-{environment}",
            "name": "contextworker",
        },
        spec={
            "replicas": 3 if environment == "prod" else 1,
            "template": {
                "spec": {
                    "serviceAccountName": "worker-executor",
                    "containers": [{
                        "name": "worker",
                        "image": f"contextunity/worker:{image_tag}",
                        "env": [
                            {"name": "ENVIRONMENT", "value": environment},
                            {"name": "WORKER_VERSION", "value": version},
                            {"name": "TEMPORAL_HOST", "value": "temporal.contextunity.ts.net:7233"},
                            {"name": "WORKER_GRPC_PORT", "value": "50054"},
                            {"name": "WORKER_DOCKER_ENABLED", "value": "true"},
                            {"name": "WORKER_K3S_ENABLED", "value": "true"},
                            {"name": "WORKER_PULUMI_ENABLED", "value": "true"},
                            {"name": "TAILSCALE_HOSTNAME", 
                             "value": f"worker-{environment}.contextunity.ts.net"},
                        ],
                        "volumeMounts": [
                            {
                                "name": "docker-sock",
                                "mountPath": "/var/run/docker.sock",
                            },
                            {
                                "name": "kube-config",
                                "mountPath": "/root/.kube/config",
                                "readOnly": True,
                            },
                        ],
                    }],
                    "volumes": [
                        {
                            "name": "docker-sock",
                            "hostPath": {"path": "/var/run/docker.sock"},
                        },
                        {
                            "name": "kube-config",
                            "configMap": {"name": "kube-config"},
                        },
                    ],
                },
            },
        },
        opts=pulumi.ResourceOptions(provider=k8s_provider),
    )
    
    return deployment
```

## Підсумок

### Що потрібно для Worker як Tool Router:

1. **Execution Environments**:
   - Docker Executor для виконання коду в контейнерах
   - k3s Executor для виконання в кластері
   - Pulumi Executor для деплою інфраструктури
   - Temporal Executor (вже є)

2. **gRPC Services**:
   - ExecutionService для виконання коду
   - ToolRegistryService для реєстрації тулзів
   - WorkerService для Temporal workflows (вже є)

3. **LangChain Tools**:
   - `execute_in_docker` tool
   - `execute_in_k3s` tool
   - `deploy_via_pulumi` tool
   - `run_temporal_workflow` tool (вже є)

4. **Конфігурація**:
   - WorkerConfig з налаштуваннями для всіх середовищ
   - Environment variables для кожного середовища

5. **Деплой**:
   - Docker Compose для локального розробки
   - k8s Deployment з ServiceAccount та RBAC
   - Pulumi для централізованого деплою

6. **Інтеграція з Router**:
   - Router автоматично знаходить тулзи через gRPC ToolRegistryService
   - Dispatcher Graph використовує тулзи Worker для виконання коду
