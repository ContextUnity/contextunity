# CLI Backends Integration Plan

Integration of CLI backends (codex-cli, openagent, and other CLI tools) as tools for the Dispatcher Agent, with full ContextUnity ecosystem integration (ContextShield, ContextZero, ContextUnit) and code execution environments.

## Overview

This plan describes how to integrate CLI-based backends as tools that can be discovered and executed by the Dispatcher Agent, following the same pattern as MCP tools and other tool discovery mechanisms. It includes:

- **ContextShield Integration**: Security filtering and audit trail
- **ContextZero Integration**: PII redaction and anonymization
- **ContextUnit Protocol**: Standardized data contracts
- **Code Execution Environments**: Docker/Pulumi/k3s for safe code execution
- **Execution Agent**: Agent that executes generated code in isolated environments

## Current State

### ✅ Existing Infrastructure
- **Tool Discovery Pattern**: `discover_all_tools()` automatically discovers tools from multiple sources
- **Tool Registration**: `register_tool()` for manual registration
- **Security Guard**: Tool-level permissions (allowed/denied lists)
- **OpenTelemetry Audit**: Tool execution spans for observability
- **MCP Integration Pattern**: Already planned for MCP servers
- **A2A Protocol**: Google's Agent-to-Agent protocol for multi-agent communication
- **ContextShield**: AI firewall with prompt injection defense, PII detection, jailbreak prevention
- **ContextZero**: Privacy proxy with PII redaction and anonymization
- **ContextUnit**: Universal data contract protocol

### ❌ Missing
- CLI backend discovery mechanism
- CLI command execution wrapper
- ContextShield integration for CLI security
- ContextZero integration for PII protection
- ContextUnit protocol compliance
- Code execution environments (Docker/Pulumi/k3s)
- Code execution agent

## Architecture

### CLI Backend Types

1. **codex-cli**: Code generation and manipulation CLI
2. **openagent**: Agent orchestration CLI
3. **Custom CLI Tools**: Any executable CLI that can be invoked with arguments
4. **Code Execution Tools**: Tools that execute generated code in isolated environments

### Integration Pattern

Follow the same pattern as MCP and A2A tools with ContextUnity ecosystem integration:
- Discover CLI tools from configuration
- Wrap CLI commands as LangChain `BaseTool`
- Apply ContextShield security filtering
- Apply ContextZero PII redaction
- Use ContextUnit for data contracts
- Register in `discover_all_tools()`
- Apply security guard checks
- Log execution via OpenTelemetry
- Support A2A protocol for agent-to-agent communication

## Implementation Plan

### Phase 1: CLI Tool Discovery Module with ContextUnity Integration

#### 1.1 Create CLI Discovery Module

```python
# contextrouter/modules/tools/cli_discovery.py

import asyncio
import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

# ContextUnity ecosystem imports
from contextcore import ContextUnit, SecurityScopes
from contextshield import Shield, ShieldResult
from contextzero import ZeroProxy, AnonymizationResult

logger = logging.getLogger(__name__)


class CLIToolConfig(BaseModel):
    """Configuration for a CLI tool."""
    
    name: str = Field(description="Tool name (used in dispatcher)")
    command: str = Field(description="CLI command to execute (e.g., 'codex-cli', 'openagent')")
    args: list[str] = Field(default_factory=list, description="Default arguments")
    cwd: str | None = Field(None, description="Working directory")
    env: dict[str, str] = Field(default_factory=dict, description="Environment variables")
    timeout: int = Field(30, description="Execution timeout in seconds")
    description: str = Field(description="Tool description for LLM")
    input_schema: dict[str, Any] | None = Field(None, description="JSON Schema for input validation")
    security_level: str = Field("read_only", description="Security level: read_only, write, admin")
    requires_scopes: list[str] = Field(default_factory=list, description="Required SecurityScopes")
    
    # ContextUnity integration flags
    use_shield: bool = Field(True, description="Apply ContextShield filtering")
    use_zero: bool = Field(True, description="Apply ContextZero PII redaction")
    execution_environment: str | None = Field(
        None,
        description="Execution environment: docker, pulumi, k3s, or None (direct)"
    )


class CLIToolWrapper(BaseTool):
    """Wrapper for CLI commands as LangChain tools with ContextUnity integration."""
    
    def __init__(
        self,
        config: CLIToolConfig,
        base_command: str,
        shield: Shield | None = None,
        zero_proxy: ZeroProxy | None = None,
    ):
        self.config = config
        self.base_command = base_command
        self.shield = shield
        self.zero_proxy = zero_proxy
        
        # Build tool description
        description = config.description
        if config.input_schema:
            description += f"\n\nInput schema: {json.dumps(config.input_schema, indent=2)}"
        
        super().__init__(
            name=f"cli_{config.name}",
            description=description,
        )
    
    async def _arun(
        self,
        **kwargs: Any,
    ) -> str:
        """Execute CLI command asynchronously with ContextUnity security."""
        # Build ContextUnit for this execution
        context_unit = ContextUnit(
            payload=kwargs,
            provenance=["tool:cli", f"tool:{self.config.name}"],
            security=SecurityScopes(
                read=self.config.requires_scopes,
                write=self.config.requires_scopes if self.config.security_level != "read_only" else [],
            ),
        )
        
        # Apply ContextShield filtering if enabled
        if self.config.use_shield and self.shield:
            shield_result: ShieldResult = await self.shield.filter(
                user_input=json.dumps(kwargs),
                context=f"CLI tool execution: {self.config.name}",
            )
            
            if not shield_result.allowed:
                raise SecurityError(
                    f"ContextShield blocked CLI tool '{self.config.name}': {shield_result.reason}"
                )
            
            # Log security event
            logger.warning(
                f"ContextShield flagged CLI tool '{self.config.name}': {shield_result.flags}"
            )
        
        # Apply ContextZero PII redaction if enabled
        if self.config.use_zero and self.zero_proxy:
            anonymized_result: AnonymizationResult = await self.zero_proxy.redact(
                text=json.dumps(kwargs),
            )
            kwargs = json.loads(anonymized_result.redacted_text)
        
        # Build command
        cmd = [self.base_command] + self.config.command.split()[1:] + self.config.args
        
        # Add kwargs as CLI arguments (sanitized)
        for key, value in kwargs.items():
            if value is not None:
                if isinstance(value, bool):
                    if value:
                        cmd.append(f"--{key}")
                elif isinstance(value, (list, dict)):
                    cmd.extend([f"--{key}", json.dumps(value)])
                else:
                    # Sanitize string values to prevent command injection
                    sanitized_value = self._sanitize_value(str(value))
                    cmd.extend([f"--{key}", sanitized_value])
        
        # Execute with timeout
        try:
            result = await asyncio.wait_for(
                self._execute_cli(cmd, context_unit),
                timeout=self.config.timeout,
            )
            
            # Restore PII if ContextZero was used
            if self.config.use_zero and self.zero_proxy:
                restored_result = await self.zero_proxy.restore(result)
                result = restored_result.restored_text
            
            return result
        except asyncio.TimeoutError:
            raise TimeoutError(
                f"CLI tool '{self.config.name}' exceeded timeout of {self.config.timeout}s"
            )
        except subprocess.CalledProcessError as e:
            raise RuntimeError(
                f"CLI tool '{self.config.name}' failed: {e.stderr.decode() if e.stderr else str(e)}"
            )
    
    def _sanitize_value(self, value: str) -> str:
        """Sanitize value to prevent command injection."""
        # Remove shell metacharacters
        dangerous_chars = [';', '&', '|', '`', '$', '(', ')', '<', '>', '\n', '\r']
        sanitized = value
        for char in dangerous_chars:
            sanitized = sanitized.replace(char, '')
        return sanitized
    
    async def _execute_cli(
        self,
        cmd: list[str],
        context_unit: ContextUnit,
    ) -> str:
        """Execute CLI command and return stdout."""
        # Use execution environment if configured
        if self.config.execution_environment:
            return await self._execute_in_environment(cmd, context_unit)
        
        # Direct execution
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=self.config.cwd,
            env={**os.environ, **self.config.env} if self.config.env else None,
        )
        
        stdout, stderr = await process.communicate()
        
        if process.returncode != 0:
            error_msg = stderr.decode() if stderr else "Unknown error"
            raise subprocess.CalledProcessError(
                process.returncode,
                cmd,
                stdout=stdout.decode() if stdout else "",
                stderr=error_msg,
            )
        
        return stdout.decode() if stdout else ""
    
    async def _execute_in_environment(
        self,
        cmd: list[str],
        context_unit: ContextUnit,
    ) -> str:
        """Execute CLI command in isolated environment (Docker/Pulumi/k3s)."""
        env_type = self.config.execution_environment
        
        if env_type == "docker":
            return await self._execute_in_docker(cmd, context_unit)
        elif env_type == "pulumi":
            return await self._execute_via_pulumi(cmd, context_unit)
        elif env_type == "k3s":
            return await self._execute_in_k3s(cmd, context_unit)
        else:
            raise ValueError(f"Unknown execution environment: {env_type}")
    
    async def _execute_in_docker(
        self,
        cmd: list[str],
        context_unit: ContextUnit,
    ) -> str:
        """Execute command in Docker container."""
        from contextrouter.modules.execution.docker import DockerExecutor
        
        executor = DockerExecutor(
            image="python:3.11-slim",
            timeout=self.config.timeout,
        )
        
        result = await executor.execute(
            command=cmd,
            context_unit=context_unit,
        )
        
        return result.stdout
    
    async def _execute_via_pulumi(
        self,
        cmd: list[str],
        context_unit: ContextUnit,
    ) -> str:
        """Execute command via Pulumi infrastructure."""
        from contextrouter.modules.execution.pulumi import PulumiExecutor
        
        executor = PulumiExecutor(
            stack_name=f"cli-{self.config.name}",
            timeout=self.config.timeout,
        )
        
        result = await executor.execute(
            command=cmd,
            context_unit=context_unit,
        )
        
        return result.stdout
    
    async def _execute_in_k3s(
        self,
        cmd: list[str],
        context_unit: ContextUnit,
    ) -> str:
        """Execute command in k3s cluster."""
        from contextrouter.modules.execution.k3s import K3sExecutor
        
        executor = K3sExecutor(
            namespace=f"cli-{self.config.name}",
            timeout=self.config.timeout,
        )
        
        result = await executor.execute(
            command=cmd,
            context_unit=context_unit,
        )
        
        return result.stdout


def discover_cli_tools(
    cli_configs: list[CLIToolConfig],
    shield: Shield | None = None,
    zero_proxy: ZeroProxy | None = None,
) -> list[BaseTool]:
    """Discover CLI tools from configuration with ContextUnity integration.
    
    Args:
        cli_configs: List of CLI tool configurations
        shield: ContextShield instance for security filtering
        zero_proxy: ContextZero proxy for PII redaction
        
    Returns:
        List of CLI tools wrapped as LangChain BaseTool
    """
    tools: list[BaseTool] = []
    
    for config in cli_configs:
        try:
            # Check if base command exists
            base_cmd = config.command.split()[0] if config.command else None
            if not base_cmd:
                logger.warning(f"Invalid CLI config for '{config.name}': missing command")
                continue
            
            # Try to find command in PATH (skip for execution environments)
            if not config.execution_environment:
                import shutil
                if not shutil.which(base_cmd):
                    logger.warning(
                        f"CLI tool '{config.name}' command '{base_cmd}' not found in PATH. "
                        "Skipping."
                    )
                    continue
            
            # Create wrapper with ContextUnity integration
            wrapper = CLIToolWrapper(config, base_cmd, shield, zero_proxy)
            tools.append(wrapper)
            logger.debug(f"Registered CLI tool: {config.name}")
            
        except Exception as e:
            logger.error(f"Failed to register CLI tool '{config.name}': {e}")
    
    return tools
```

#### 1.2 Configuration Schema

```python
# contextrouter/core/config/providers.py

class CLIConfig(BaseModel):
    """CLI backend configuration."""
    
    enabled: bool = False
    tools: list[dict[str, Any]] = Field(
        default_factory=list,
        description="List of CLI tool configurations"
    )
    
    # ContextUnity integration
    shield_enabled: bool = Field(True, description="Enable ContextShield filtering")
    zero_enabled: bool = Field(True, description="Enable ContextZero PII redaction")
```

#### 1.3 Integration in Tool Discovery

```python
# contextrouter/modules/tools/__init__.py

def discover_all_tools() -> list[BaseTool]:
    tools = []
    
    # ... existing discovery (connectors, commerce, news_engine, redis, mcp) ...
    
    # Discover CLI tools (NEW - follows same pattern with ContextUnity integration)
    try:
        from contextrouter.modules.tools.cli_discovery import (
            CLIToolConfig,
            discover_cli_tools,
        )
        from contextrouter.core import get_core_config
        
        # Initialize ContextUnity components
        shield = None
        zero_proxy = None
        
        config = get_core_config()
        if hasattr(config, "cli") and config.cli.enabled:
            # Initialize ContextShield if enabled
            if config.cli.shield_enabled:
                try:
                    from contextshield import Shield
                    shield = Shield()
                except ImportError:
                    logger.warning("ContextShield not available, CLI security filtering disabled")
            
            # Initialize ContextZero if enabled
            if config.cli.zero_enabled:
                try:
                    from contextzero import ZeroProxy
                    zero_proxy = ZeroProxy()
                except ImportError:
                    logger.warning("ContextZero not available, CLI PII redaction disabled")
            
            # Parse CLI tool configs
            cli_configs = [
                CLIToolConfig(**tool_config)
                for tool_config in config.cli.tools
            ]
            
            cli_tools = discover_cli_tools(cli_configs, shield, zero_proxy)
            tools.extend(cli_tools)
            logger.info(f"Discovered {len(cli_tools)} CLI tools")
    except ImportError as e:
        logger.debug(f"CLI tools not available: {e}")
    except Exception as e:
        logger.warning(f"Failed to discover CLI tools: {e}")
    
    logger.info(f"Discovered {len(tools)} tools total (including CLI)")
    return tools
```

### Phase 2: Configuration with Additional Tools

#### 2.1 Settings Configuration

```toml
# config/settings.toml

[cli]
enabled = true
shield_enabled = true
zero_enabled = true

tools = [
    # Code generation tools
    {
        name = "codex_generate"
        command = "codex-cli generate"
        description = "Generate code using codex-cli. Accepts 'prompt' (string) and 'language' (string, optional)."
        input_schema = {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Code generation prompt"},
                "language": {"type": "string", "description": "Target language (python, javascript, etc.)"}
            },
            "required": ["prompt"]
        }
        timeout = 60
        security_level = "write"
        requires_scopes = ["code:write"]
        use_shield = true
        use_zero = true
    },
    
    # Agent orchestration
    {
        name = "openagent_run"
        command = "openagent run"
        description = "Run an agent task using openagent. Accepts 'task' (string) and 'config' (object, optional)."
        input_schema = {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "Task description"},
                "config": {"type": "object", "description": "Agent configuration"}
            },
            "required": ["task"]
        }
        timeout = 120
        security_level = "write"
        requires_scopes = ["agent:execute"]
        use_shield = true
        use_zero = true
    },
    
    # Git operations
    {
        name = "git_status"
        command = "git status"
        description = "Get git repository status. Accepts 'path' (string, optional) for repository path."
        input_schema = {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Repository path (default: current directory)"}
            }
        }
        timeout = 10
        security_level = "read_only"
        requires_scopes = []
        use_shield = true
        use_zero = false  # Git status doesn't need PII redaction
    },
    
    # Code execution in Docker
    {
        name = "execute_python_docker"
        command = "python"
        description = "Execute Python code in isolated Docker container. Accepts 'code' (string) and 'timeout' (int, optional)."
        input_schema = {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python code to execute"},
                "timeout": {"type": "integer", "description": "Execution timeout in seconds", "default": 30}
            },
            "required": ["code"]
        }
        timeout = 60
        security_level = "write"
        requires_scopes = ["code:execute"]
        execution_environment = "docker"
        use_shield = true
        use_zero = true
    },
    
    # Infrastructure provisioning via Pulumi
    {
        name = "pulumi_deploy"
        command = "pulumi up"
        description = "Deploy infrastructure via Pulumi. Accepts 'stack' (string), 'config' (object), and 'preview' (bool)."
        input_schema = {
            "type": "object",
            "properties": {
                "stack": {"type": "string", "description": "Pulumi stack name"},
                "config": {"type": "object", "description": "Stack configuration"},
                "preview": {"type": "boolean", "description": "Preview changes only", "default": false}
            },
            "required": ["stack"]
        }
        timeout = 300
        security_level = "admin"
        requires_scopes = ["infra:deploy"]
        execution_environment = "pulumi"
        use_shield = true
        use_zero = false  # Infrastructure configs don't need PII redaction
    },
    
    # Kubernetes operations via k3s
    {
        name = "k3s_deploy"
        command = "kubectl apply"
        description = "Deploy to k3s cluster. Accepts 'manifest' (string) and 'namespace' (string, optional)."
        input_schema = {
            "type": "object",
            "properties": {
                "manifest": {"type": "string", "description": "Kubernetes manifest YAML"},
                "namespace": {"type": "string", "description": "Target namespace", "default": "default"}
            },
            "required": ["manifest"]
        }
        timeout = 120
        security_level = "admin"
        requires_scopes = ["k8s:deploy"]
        execution_environment = "k3s"
        use_shield = true
        use_zero = false
    },
    
    # Database operations
    {
        name = "psql_query"
        command = "psql"
        description = "Execute PostgreSQL query. Accepts 'query' (string), 'database' (string), and 'host' (string, optional)."
        input_schema = {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "SQL query"},
                "database": {"type": "string", "description": "Database name"},
                "host": {"type": "string", "description": "Database host", "default": "localhost"}
            },
            "required": ["query", "database"]
        }
        timeout = 30
        security_level = "write"
        requires_scopes = ["db:read", "db:write"]
        use_shield = true
        use_zero = true  # Queries may contain PII
    },
    
    # File operations
    {
        name = "file_read"
        command = "cat"
        description = "Read file contents. Accepts 'path' (string)."
        input_schema = {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path"}
            },
            "required": ["path"]
        }
        timeout = 10
        security_level = "read_only"
        requires_scopes = ["file:read"]
        use_shield = true
        use_zero = true
    },
    
    # System monitoring
    {
        name = "system_stats"
        command = "top -bn1"
        description = "Get system statistics. Accepts no parameters."
        input_schema = {
            "type": "object",
            "properties": {}
        }
        timeout = 5
        security_level = "read_only"
        requires_scopes = []
        use_shield = true
        use_zero = false
    }
]
```

### Phase 3: Code Execution Agent

#### 3.1 Code Execution Agent Module

```python
# contextrouter/modules/execution/agent.py

"""
Code Execution Agent - Executes generated code in isolated environments.
"""

import asyncio
import json
import logging
from typing import Any

from contextcore import ContextUnit, SecurityScopes
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from contextrouter.cortex.runners.dispatcher import invoke_dispatcher

logger = logging.getLogger(__name__)


class CodeExecutionAgent:
    """Agent that executes generated code in isolated environments."""
    
    def __init__(
        self,
        execution_environment: str = "docker",
        timeout: int = 60,
    ):
        self.execution_environment = execution_environment
        self.timeout = timeout
    
    async def execute_generated_code(
        self,
        code: str,
        language: str = "python",
        context_unit: ContextUnit | None = None,
    ) -> dict[str, Any]:
        """Execute generated code using dispatcher agent.
        
        Args:
            code: Generated code to execute
            language: Programming language
            context_unit: ContextUnit for provenance and security
            
        Returns:
            Execution result with stdout, stderr, return_code
        """
        # Use dispatcher agent to execute code
        messages = [
            SystemMessage(content=self._build_system_prompt(language)),
            HumanMessage(content=f"Execute this {language} code:\n\n```{language}\n{code}\n```"),
        ]
        
        # Invoke dispatcher with code execution tool
        result = await invoke_dispatcher(
            messages=messages,
            session_id=context_unit.trace_id if context_unit else "code_exec",
            platform="code_execution_agent",
            metadata={
                "language": language,
                "execution_environment": self.execution_environment,
            },
            allowed_tools=[f"cli_execute_{language}_{self.execution_environment}"],
            max_iterations=5,
        )
        
        return self._parse_execution_result(result)
    
    def _build_system_prompt(self, language: str) -> str:
        """Build system prompt for code execution."""
        return f"""You are a code execution agent. Your task is to execute {language} code safely.

Rules:
1. Execute code in isolated environment ({self.execution_environment})
2. Return stdout, stderr, and return_code
3. Handle errors gracefully
4. Never execute code that could harm the system
5. Use the appropriate CLI tool for code execution

Available tools:
- cli_execute_python_docker: Execute Python code in Docker
- cli_execute_javascript_docker: Execute JavaScript code in Docker
- cli_execute_rust_docker: Execute Rust code in Docker

Always use the appropriate tool for the language."""
    
    def _parse_execution_result(self, result: dict[str, Any]) -> dict[str, Any]:
        """Parse execution result from dispatcher response."""
        messages = result.get("messages", [])
        
        # Extract tool execution results
        execution_result = {
            "stdout": "",
            "stderr": "",
            "return_code": 0,
            "success": False,
        }
        
        for message in messages:
            if hasattr(message, "content") and isinstance(message.content, str):
                # Try to parse JSON result
                try:
                    parsed = json.loads(message.content)
                    if "stdout" in parsed:
                        execution_result.update(parsed)
                        execution_result["success"] = parsed.get("return_code", 1) == 0
                except json.JSONDecodeError:
                    # Fallback to text content
                    execution_result["stdout"] = message.content
        
        return execution_result


# Integration with dispatcher agent
async def execute_code_via_dispatcher(
    code: str,
    language: str = "python",
    execution_environment: str = "docker",
    context_unit: ContextUnit | None = None,
) -> dict[str, Any]:
    """Execute code via dispatcher agent."""
    agent = CodeExecutionAgent(
        execution_environment=execution_environment,
    )
    
    return await agent.execute_generated_code(
        code=code,
        language=language,
        context_unit=context_unit,
    )
```

#### 3.2 Execution Environment Modules

```python
# contextrouter/modules/execution/docker.py

"""Docker-based code execution."""

import asyncio
import json
import logging
from typing import Any

from contextcore import ContextUnit

logger = logging.getLogger(__name__)


class DockerExecutor:
    """Execute commands in Docker containers."""
    
    def __init__(
        self,
        image: str = "python:3.11-slim",
        timeout: int = 60,
    ):
        self.image = image
        self.timeout = timeout
    
    async def execute(
        self,
        command: list[str],
        context_unit: ContextUnit | None = None,
    ) -> dict[str, Any]:
        """Execute command in Docker container."""
        import docker
        
        client = docker.from_env()
        
        try:
            container = client.containers.run(
                image=self.image,
                command=command,
                detach=True,
                remove=True,
                mem_limit="512m",
                cpu_period=100000,
                cpu_quota=50000,  # 50% CPU
            )
            
            # Wait for completion with timeout
            try:
                result = container.wait(timeout=self.timeout)
                logs = container.logs(stdout=True, stderr=True).decode()
                
                return {
                    "stdout": logs,
                    "stderr": "",
                    "return_code": result.get("StatusCode", 1),
                }
            except Exception as e:
                container.kill()
                raise TimeoutError(f"Docker execution exceeded timeout: {e}")
        finally:
            client.close()
```

```python
# contextrouter/modules/execution/pulumi.py

"""Pulumi-based infrastructure execution."""

import asyncio
import logging
from typing import Any

from contextcore import ContextUnit

logger = logging.getLogger(__name__)


class PulumiExecutor:
    """Execute commands via Pulumi infrastructure."""
    
    def __init__(
        self,
        stack_name: str,
        timeout: int = 300,
    ):
        self.stack_name = stack_name
        self.timeout = timeout
    
    async def execute(
        self,
        command: list[str],
        context_unit: ContextUnit | None = None,
    ) -> dict[str, Any]:
        """Execute command via Pulumi stack."""
        import subprocess
        
        # Run pulumi command
        cmd = ["pulumi", "up", "--stack", self.stack_name] + command
        
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        
        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=self.timeout,
        )
        
        return {
            "stdout": stdout.decode() if stdout else "",
            "stderr": stderr.decode() if stderr else "",
            "return_code": process.returncode,
        }
```

```python
# contextrouter/modules/execution/k3s.py

"""k3s-based Kubernetes execution."""

import asyncio
import logging
from typing import Any

from contextcore import ContextUnit

logger = logging.getLogger(__name__)


class K3sExecutor:
    """Execute commands in k3s cluster."""
    
    def __init__(
        self,
        namespace: str = "default",
        timeout: int = 120,
    ):
        self.namespace = namespace
        self.timeout = timeout
    
    async def execute(
        self,
        command: list[str],
        context_unit: ContextUnit | None = None,
    ) -> dict[str, Any]:
        """Execute command in k3s cluster."""
        import subprocess
        
        # Create job in k3s
        job_name = f"cli-exec-{context_unit.trace_id[:8]}" if context_unit else "cli-exec"
        
        # Build kubectl command
        cmd = [
            "kubectl",
            "create",
            "job",
            job_name,
            f"--image={command[0]}",
            f"--namespace={self.namespace}",
            "--",
        ] + command[1:]
        
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        
        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=self.timeout,
        )
        
        return {
            "stdout": stdout.decode() if stdout else "",
            "stderr": stderr.decode() if stderr else "",
            "return_code": process.returncode,
        }
```

### Phase 4: Security Integration with ContextShield

#### 4.1 ContextShield Integration

```python
# contextrouter/modules/tools/cli_discovery.py

from contextshield import Shield, ShieldResult

class CLIToolWrapper(BaseTool):
    # ... existing code ...
    
    async def _arun(self, **kwargs: Any) -> str:
        """Execute CLI command with ContextShield security."""
        # Build ContextUnit
        context_unit = ContextUnit(
            payload=kwargs,
            provenance=["tool:cli", f"tool:{self.config.name}"],
            security=SecurityScopes(
                read=self.config.requires_scopes,
                write=self.config.requires_scopes if self.config.security_level != "read_only" else [],
            ),
        )
        
        # Apply ContextShield filtering
        if self.config.use_shield and self.shield:
            shield_result: ShieldResult = await self.shield.filter(
                user_input=json.dumps(kwargs),
                context=f"CLI tool execution: {self.config.name}",
            )
            
            if not shield_result.allowed:
                # Log security event
                logger.warning(
                    f"ContextShield blocked CLI tool '{self.config.name}': {shield_result.reason}",
                    extra={
                        "tool": self.config.name,
                        "reason": shield_result.reason,
                        "flags": shield_result.flags,
                        "trace_id": context_unit.trace_id,
                    }
                )
                raise SecurityError(
                    f"ContextShield blocked CLI tool '{self.config.name}': {shield_result.reason}"
                )
            
            # Log flagged but allowed requests
            if shield_result.flags:
                logger.info(
                    f"ContextShield flagged CLI tool '{self.config.name}': {shield_result.flags}",
                    extra={
                        "tool": self.config.name,
                        "flags": shield_result.flags,
                        "trace_id": context_unit.trace_id,
                    }
                )
        
        # ... rest of execution ...
```

### Phase 5: ContextZero Integration for PII Protection

#### 5.1 ContextZero Integration

```python
# contextrouter/modules/tools/cli_discovery.py

from contextzero import ZeroProxy, AnonymizationResult

class CLIToolWrapper(BaseTool):
    # ... existing code ...
    
    async def _arun(self, **kwargs: Any) -> str:
        """Execute CLI command with ContextZero PII redaction."""
        # ... ContextShield filtering ...
        
        # Apply ContextZero PII redaction
        original_kwargs = kwargs.copy()
        if self.config.use_zero and self.zero_proxy:
            anonymized_result: AnonymizationResult = await self.zero_proxy.redact(
                text=json.dumps(kwargs),
            )
            kwargs = json.loads(anonymized_result.redacted_text)
            
            logger.debug(
                f"ContextZero redacted PII for CLI tool '{self.config.name}'",
                extra={
                    "tool": self.config.name,
                    "redacted_entities": anonymized_result.entities,
                    "trace_id": context_unit.trace_id,
                }
            )
        
        # ... execute command ...
        
        # Restore PII in output if ContextZero was used
        if self.config.use_zero and self.zero_proxy:
            restored_result = await self.zero_proxy.restore(result)
            result = restored_result.restored_text
            
            logger.debug(
                f"ContextZero restored PII in output for CLI tool '{self.config.name}'",
                extra={
                    "tool": self.config.name,
                    "trace_id": context_unit.trace_id,
                }
            )
        
        return result
```

### Phase 6: ContextUnit Protocol Compliance

#### 6.1 ContextUnit Integration

All CLI tool executions use ContextUnit for:
- **Provenance tracking**: Track tool execution chain
- **Security scopes**: Enforce access control
- **Metrics**: Track execution time, cost, etc.
- **Trace correlation**: Link to OpenTelemetry traces

```python
# contextrouter/modules/tools/cli_discovery.py

from contextcore import ContextUnit, SecurityScopes

class CLIToolWrapper(BaseTool):
    # ... existing code ...
    
    async def _arun(self, **kwargs: Any) -> str:
        """Execute CLI command with ContextUnit protocol."""
        # Build ContextUnit
        context_unit = ContextUnit(
            payload=kwargs,
            provenance=["tool:cli", f"tool:{self.config.name}"],
            security=SecurityScopes(
                read=self.config.requires_scopes,
                write=self.config.requires_scopes if self.config.security_level != "read_only" else [],
            ),
            metrics={
                "tool_name": self.config.name,
                "execution_environment": self.config.execution_environment or "direct",
            },
        )
        
        # ... execution with ContextUnit ...
        
        # Update metrics
        context_unit.metrics.update({
            "execution_time_ms": execution_time * 1000,
            "success": success,
        })
        
        return result
```

## Example Usage

### Configuration

```toml
[cli]
enabled = true
shield_enabled = true
zero_enabled = true

tools = [
    {
        name = "codex_generate"
        command = "codex-cli generate"
        description = "Generate code from natural language prompt"
        input_schema = {
            "type": "object",
            "properties": {
                "prompt": {"type": "string"},
                "language": {"type": "string"}
            },
            "required": ["prompt"]
        }
        timeout = 60
        security_level = "write"
        requires_scopes = ["code:write"]
        use_shield = true
        use_zero = true
    },
    {
        name = "execute_python_docker"
        command = "python"
        description = "Execute Python code in Docker"
        execution_environment = "docker"
        timeout = 60
        security_level = "write"
        requires_scopes = ["code:execute"]
    }
]
```

### Dispatcher Agent Usage

```python
from contextrouter import invoke_dispatcher
from contextcore import ContextUnit, SecurityScopes

# Create ContextUnit
context_unit = ContextUnit(
    payload={"prompt": "Generate a fibonacci function"},
    provenance=["user:alice", "platform:web"],
    security=SecurityScopes(read=["code:write"]),
)

# Invoke dispatcher
result = await invoke_dispatcher(
    messages=[
        {
            "role": "user",
            "content": "Generate a Python function to calculate fibonacci numbers using codex-cli, then execute it"
        }
    ],
    session_id="my_session",
    platform="python",
    allowed_tools=["cli_codex_generate", "cli_execute_python_docker"],
    context_unit=context_unit,
)
```

The dispatcher agent will:
1. Discover `cli_codex_generate` and `cli_execute_python_docker` tools
2. Apply ContextShield filtering (check for prompt injection, PII, jailbreak)
3. Apply ContextZero PII redaction
4. Check security guard (requires `code:write` and `code:execute` scopes)
5. Execute `codex-cli generate --prompt "..." --language python`
6. Execute generated code in Docker container
7. Restore PII in output via ContextZero
8. Log execution via OpenTelemetry with ContextUnit trace correlation
9. Return result to agent

## Security Considerations

### 1. Command Injection Prevention

- **Never** allow user input directly in command construction
- Use structured arguments (kwargs → CLI flags)
- Validate input against JSON Schema
- Sanitize all user-provided values
- **ContextShield filtering**: Block malicious inputs before execution

### 2. Path Traversal Prevention

- Validate `cwd` paths
- Use absolute paths only
- Restrict filesystem access via SecurityScopes
- **Execution environments**: Isolate file system access

### 3. PII Protection

- **ContextZero integration**: Redact PII before execution
- Restore PII only in authorized outputs
- Never log PII in audit trails
- **ContextShield PII detection**: Additional layer of protection

### 4. Resource Limits

- Timeout enforcement (default: 30s, configurable per tool)
- Memory limits (via Docker/k3s configuration)
- CPU limits (via execution environment)
- Rate limiting per tool

### 5. Audit Trail

- All CLI executions logged via OpenTelemetry
- ContextUnit trace correlation
- ContextShield security events
- ContextZero PII redaction events
- Include: command, arguments, output (truncated), execution time, success/failure

## Testing Strategy

### Unit Tests

```python
# tests/modules/tools/test_cli_discovery.py

async def test_cli_tool_with_shield():
    shield = Shield()
    config = CLIToolConfig(
        name="test_tool",
        command="echo",
        args=["hello"],
        description="Test tool",
        use_shield=True,
    )
    wrapper = CLIToolWrapper(config, "echo", shield=shield)
    result = await wrapper._arun()
    assert "hello" in result

async def test_cli_tool_with_zero():
    zero_proxy = ZeroProxy()
    config = CLIToolConfig(
        name="test_tool",
        command="echo",
        args=["hello"],
        description="Test tool",
        use_zero=True,
    )
    wrapper = CLIToolWrapper(config, "echo", zero_proxy=zero_proxy)
    result = await wrapper._arun(text="My email is test@example.com")
    # PII should be redacted
    assert "test@example.com" not in result or "***REDACTED***" in result

async def test_docker_execution():
    config = CLIToolConfig(
        name="python_exec",
        command="python",
        execution_environment="docker",
    )
    wrapper = CLIToolWrapper(config, "python")
    result = await wrapper._arun(code="print('Hello, World!')")
    assert "Hello, World!" in result
```

### Integration Tests

```python
async def test_code_execution_agent():
    agent = CodeExecutionAgent(execution_environment="docker")
    context_unit = ContextUnit(
        payload={},
        provenance=["test"],
        security=SecurityScopes(read=["code:execute"]),
    )
    
    result = await agent.execute_generated_code(
        code="print('Hello')",
        language="python",
        context_unit=context_unit,
    )
    
    assert result["success"]
    assert "Hello" in result["stdout"]
```

## Implementation Checklist

### Phase 1: Core Discovery with ContextUnity
- [ ] Create `cli_discovery.py` module
- [ ] Implement `CLIToolConfig` model with ContextUnity flags
- [ ] Implement `CLIToolWrapper` class with ContextShield/ContextZero integration
- [ ] Implement `discover_cli_tools()` function
- [ ] Add CLI config to `providers.py`
- [ ] Integrate in `discover_all_tools()`

### Phase 2: Configuration
- [ ] Add CLI section to `settings.toml` with ContextUnity flags
- [ ] Document CLI tool configuration format
- [ ] Create example configurations for all tool types

### Phase 3: Security Integration
- [ ] Integrate ContextShield filtering
- [ ] Integrate ContextZero PII redaction
- [ ] Integrate with security guard node
- [ ] Add input validation
- [ ] Add output sanitization
- [ ] Add rate limiting

### Phase 4: Execution Environments
- [ ] Implement Docker executor
- [ ] Implement Pulumi executor
- [ ] Implement k3s executor
- [ ] Create execution environment modules

### Phase 5: Code Execution Agent
- [ ] Implement `CodeExecutionAgent` class
- [ ] Integrate with dispatcher agent
- [ ] Add code execution tools to CLI discovery
- [ ] Test end-to-end code generation and execution

### Phase 6: Observability
- [ ] Add OpenTelemetry spans with ContextUnit correlation
- [ ] Add execution metrics
- [ ] Add error tracking
- [ ] Add ContextShield security event logging
- [ ] Add ContextZero PII redaction logging

### Phase 7: Testing
- [ ] Unit tests for CLI wrapper with ContextUnity
- [ ] Integration tests for discovery
- [ ] Security tests (command injection, path traversal)
- [ ] Performance tests (timeout, rate limiting)
- [ ] Code execution agent tests

## Future Enhancements

1. **Dynamic CLI Discovery**: Auto-discover CLI tools by scanning PATH
2. **CLI Tool Versioning**: Track CLI tool versions
3. **CLI Tool Health Checks**: Verify CLI tools are available before registration
4. **CLI Tool Caching**: Cache CLI tool outputs for repeated queries
5. **CLI Tool Streaming**: Stream CLI output in real-time (for long-running commands)
6. **Multi-language Execution**: Support for more languages in execution environments
7. **Execution Environment Auto-scaling**: Auto-scale Docker/k3s resources based on load
8. **Code Analysis**: Pre-execution code analysis for security vulnerabilities

## A2A Protocol Integration (Google Agent-to-Agent)

### Overview

Google's A2A (Agent-to-Agent) protocol enables structured communication between agents in multi-agent systems. Integration follows the same pattern as MCP tools, allowing dispatcher agent to delegate tasks to other agents via A2A protocol.

### A2A Tool Discovery Module

```python
# contextrouter/modules/tools/a2a_discovery.py

import asyncio
import json
import logging
from typing import Any

from langchain_core.tools import BaseTool
from contextcore import ContextUnit, SecurityScopes
from contextrouter.modules.protocols.a2a import A2AMessage

logger = logging.getLogger(__name__)


class A2AToolWrapper(BaseTool):
    """Wrapper for A2A agent tools as LangChain BaseTool."""
    
    def __init__(
        self,
        agent_name: str,
        agent_endpoint: str,
        tool_name: str,
        description: str,
        input_schema: dict[str, Any] | None = None,
    ):
        self.agent_name = agent_name
        self.agent_endpoint = agent_endpoint
        self.tool_name = tool_name
        
        # Build tool description
        tool_description = description
        if input_schema:
            tool_description += f"\n\nInput schema: {json.dumps(input_schema, indent=2)}"
        
        super().__init__(
            name=f"a2a_{agent_name}_{tool_name}",
            description=tool_description,
        )
    
    async def _arun(self, **kwargs: Any) -> str:
        """Execute A2A tool by sending message to agent."""
        # Build A2A message
        context_unit = ContextUnit(
            payload=kwargs,
            provenance=["tool:a2a", f"agent:{self.agent_name}", f"tool:{self.tool_name}"],
            security=SecurityScopes(read=[], write=[]),
        )
        
        a2a_message = A2AMessage(
            from_agent="dispatcher",
            to_agent=self.agent_name,
            payload=context_unit,
            token_id="",  # Will be set by A2A client
            delegation_type=self.tool_name,
        )
        
        # Send via A2A client
        from contextrouter.modules.protocols.a2a_client import A2AClient
        
        client = A2AClient(endpoint=self.agent_endpoint)
        response = await client.send(a2a_message)
        
        # Extract result from response
        if response.payload:
            return json.dumps(response.payload.payload)
        
        return ""


async def discover_a2a_tools(
    a2a_configs: list[dict[str, Any]]
) -> list[BaseTool]:
    """Discover tools from A2A agents.
    
    Args:
        a2a_configs: List of A2A agent configs
        [
            {
                "name": "research_agent",
                "endpoint": "http://localhost:8001/a2a",
                "tools": [
                    {
                        "name": "search",
                        "description": "Search for information",
                        "input_schema": {...}
                    }
                ]
            }
        ]
    
    Returns:
        List of A2A tools wrapped as LangChain BaseTool
    """
    tools: list[BaseTool] = []
    
    for config in a2a_configs:
        try:
            agent_name = config["name"]
            agent_endpoint = config["endpoint"]
            agent_tools = config.get("tools", [])
            
            # Create wrapper for each tool
            for tool_config in agent_tools:
                wrapper = A2AToolWrapper(
                    agent_name=agent_name,
                    agent_endpoint=agent_endpoint,
                    tool_name=tool_config["name"],
                    description=tool_config.get("description", ""),
                    input_schema=tool_config.get("input_schema"),
                )
                tools.append(wrapper)
                logger.debug(f"Registered A2A tool: {agent_name}.{tool_config['name']}")
                
        except Exception as e:
            logger.error(f"Failed to register A2A agent '{config.get('name', 'unknown')}': {e}")
    
    return tools
```

### A2A Client Implementation

```python
# contextrouter/modules/protocols/a2a_client.py

"""A2A (Google Agent-to-Agent) protocol client."""

import asyncio
import json
import logging
from typing import Any

import httpx
from contextrouter.modules.protocols.a2a import A2AMessage

logger = logging.getLogger(__name__)


class A2AClient:
    """Client for Google A2A protocol communication."""
    
    def __init__(self, endpoint: str, timeout: int = 30):
        self.endpoint = endpoint
        self.timeout = timeout
    
    async def send(self, message: A2AMessage) -> A2AMessage:
        """Send A2A message to agent endpoint.
        
        Args:
            message: A2A message to send
            
        Returns:
            Response A2A message
        """
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                # Serialize message
                payload = {
                    "from_agent": message.from_agent,
                    "to_agent": message.to_agent,
                    "payload": message.payload.model_dump() if hasattr(message.payload, "model_dump") else message.payload,
                    "token_id": message.token_id,
                    "delegation_type": message.delegation_type,
                }
                
                # Send POST request
                response = await client.post(
                    self.endpoint,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                )
                
                response.raise_for_status()
                
                # Parse response
                response_data = response.json()
                return A2AMessage(**response_data)
                
            except httpx.HTTPError as e:
                logger.error(f"A2A request failed: {e}")
                raise RuntimeError(f"A2A communication failed: {e}") from e
```

### A2A Configuration Schema

```python
# contextrouter/core/config/providers.py

class A2AConfig(BaseModel):
    """A2A (Google Agent-to-Agent) protocol configuration."""
    
    enabled: bool = False
    agents: list[dict[str, Any]] = Field(
        default_factory=list,
        description="List of A2A agent configurations"
    )
```

### Integration in Tool Discovery

```python
# contextrouter/modules/tools/__init__.py

def discover_all_tools() -> list[BaseTool]:
    tools = []
    
    # ... existing discovery (connectors, commerce, news_engine, redis) ...
    
    # Discover MCP tools
    try:
        from contextrouter.modules.tools.mcp_discovery import discover_mcp_tools
        from contextrouter.core import get_core_config
        
        config = get_core_config()
        if hasattr(config, "mcp") and config.mcp.enabled:
            import asyncio
            try:
                mcp_tools = asyncio.run(discover_mcp_tools(config.mcp.servers))
                tools.extend(mcp_tools)
            except Exception as e:
                logger.warning(f"Failed to discover MCP tools: {e}")
    except ImportError:
        logger.debug("MCP tools not available")
    
    # Discover A2A tools (NEW - follows same pattern as MCP)
    try:
        from contextrouter.modules.tools.a2a_discovery import discover_a2a_tools
        from contextrouter.core import get_core_config
        
        config = get_core_config()
        if hasattr(config, "a2a") and config.a2a.enabled:
            import asyncio
            try:
                a2a_tools = asyncio.run(discover_a2a_tools(config.a2a.agents))
                tools.extend(a2a_tools)
                logger.info(f"Discovered {len(a2a_tools)} A2A tools")
            except Exception as e:
                logger.warning(f"Failed to discover A2A tools: {e}")
    except ImportError:
        logger.debug("A2A tools not available")
    
    # ... CLI tools discovery ...
    
    logger.info(f"Discovered {len(tools)} tools total (including MCP, A2A, CLI)")
    return tools
```

### A2A Configuration Example

```toml
# config/settings.toml

[a2a]
enabled = true
agents = [
    {
        name = "research_agent"
        endpoint = "http://localhost:8001/a2a"
        tools = [
            {
                name = "search"
                description = "Search for information using research agent"
                input_schema = {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query"},
                        "max_results": {"type": "integer", "description": "Maximum results", "default": 10}
                    },
                    "required": ["query"]
                }
            },
            {
                name = "summarize"
                description = "Summarize documents using research agent"
                input_schema = {
                    "type": "object",
                    "properties": {
                        "documents": {"type": "array", "description": "Documents to summarize"},
                        "max_length": {"type": "integer", "description": "Maximum summary length", "default": 500}
                    },
                    "required": ["documents"]
                }
            }
        ]
    },
    {
        name = "summarization_agent"
        endpoint = "http://localhost:8002/a2a"
        tools = [
            {
                name = "summarize"
                description = "Summarize text content"
                input_schema = {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "Text to summarize"},
                        "style": {"type": "string", "description": "Summary style", "default": "bullet_points"}
                    },
                    "required": ["text"]
                }
            }
        ]
    }
]
```

### A2A Usage Example

```python
from contextrouter import invoke_dispatcher

# Dispatcher agent can now use A2A tools
result = await invoke_dispatcher(
    messages=[
        {
            "role": "user",
            "content": "Search for information about Python async programming using research agent, then summarize the results"
        }
    ],
    session_id="my_session",
    platform="python",
    allowed_tools=["a2a_research_agent_search", "a2a_summarization_agent_summarize"],
)
```

The dispatcher agent will:
1. Discover A2A tools from configured agents
2. Use `a2a_research_agent_search` to search for information
3. Use `a2a_summarization_agent_summarize` to summarize results
4. All communication goes through A2A protocol with ContextUnit payloads
5. Full audit trail via OpenTelemetry

## References

- MCP Integration Plan: `plans/router/done/dispatcher_security_improvements.md`
- A2A Protocol: Google's Agent-to-Agent protocol for multi-agent communication
- Tool Discovery Pattern: `contextrouter/src/contextrouter/modules/tools/__init__.py`
- Security Guard: `contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py`
- OpenTelemetry Audit: `plans/router/done/dispatcher_security_improvements.md` (Section 6)
- ContextShield: `services/contextshield/README.md`
- ContextZero: `services/contextzero/README.md`
- ContextUnit Protocol: `services/contextcore/README.md`
