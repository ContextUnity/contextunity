"""API endpoints for the dispatcher agent.

This module provides HTTP API endpoints for accessing the always-active
dispatcher agent via REST API.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from contextrouter.cortex.runners.dispatcher import invoke_dispatcher, stream_dispatcher

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/dispatcher", tags=["dispatcher"])


# ============================================================================
# Request/Response Models
# ============================================================================


class Message(BaseModel):
    """Message model for API requests."""
    
    role: str = Field(..., description="Message role (user, assistant, system)")
    content: str = Field(..., description="Message content")


class DispatcherRequest(BaseModel):
    """Request model for dispatcher agent."""
    
    messages: list[Message] = Field(..., description="List of messages")
    session_id: str = Field(default="default", description="Session identifier")
    platform: str = Field(default="api", description="Platform identifier")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional metadata")
    max_iterations: int = Field(default=10, ge=1, le=50, description="Maximum iterations")
    allowed_tools: list[str] = Field(
        default_factory=list,
        description="List of allowed tool names. Empty list = all tools allowed. ['*'] = all tools.",
    )
    denied_tools: list[str] = Field(
        default_factory=list,
        description="List of denied tool names (blacklist). Takes precedence over allowed_tools.",
    )


class DispatcherResponse(BaseModel):
    """Response model for dispatcher agent."""
    
    result: dict[str, Any] = Field(..., description="Agent execution result")
    session_id: str = Field(..., description="Session identifier")


# ============================================================================
# Endpoints
# ============================================================================


@router.post("/invoke", response_model=DispatcherResponse)
async def invoke_dispatcher_endpoint(request: DispatcherRequest) -> DispatcherResponse:
    """Invoke the dispatcher agent (non-streaming).
    
    Args:
        request: Dispatcher request with messages and configuration
        
    Returns:
        Dispatcher response with execution result
    """
    try:
        # Convert messages to dict format
        messages = [{"role": msg.role, "content": msg.content} for msg in request.messages]
        
        result = await invoke_dispatcher(
            messages=messages,
            session_id=request.session_id,
            platform=request.platform,
            metadata=request.metadata,
            max_iterations=request.max_iterations,
            allowed_tools=request.allowed_tools,
            denied_tools=request.denied_tools,
        )
        
        return DispatcherResponse(
            result=result,
            session_id=request.session_id,
        )
    except Exception as e:
        logger.error(f"Error invoking dispatcher: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/stream")
async def stream_dispatcher_endpoint(request: DispatcherRequest) -> Any:
    """Stream results from the dispatcher agent.
    
    Args:
        request: Dispatcher request with messages and configuration
        
    Yields:
        Server-Sent Events (SSE) with agent execution events
    """
    from fastapi.responses import StreamingResponse
    import json
    
    async def event_generator() -> Any:
        try:
            # Convert messages to dict format
            messages = [{"role": msg.role, "content": msg.content} for msg in request.messages]
            
            async for event in stream_dispatcher(
                messages=messages,
                session_id=request.session_id,
                platform=request.platform,
                metadata=request.metadata,
                max_iterations=request.max_iterations,
                allowed_tools=request.allowed_tools,
                denied_tools=request.denied_tools,
            ):
                # Format as SSE
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            logger.error(f"Error streaming dispatcher: {e}", exc_info=True)
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Health check endpoint for dispatcher service.
    
    Returns:
        Health status
    """
    try:
        from contextrouter.cortex.services.dispatcher import get_dispatcher_service
        
        service = get_dispatcher_service()
        # Try to access the graph to ensure it's initialized
        _ = service.graph
        
        return {"status": "healthy", "service": "dispatcher"}
    except Exception as e:
        logger.error(f"Health check failed: {e}", exc_info=True)
        raise HTTPException(status_code=503, detail=str(e)) from e


__all__ = ["router"]
