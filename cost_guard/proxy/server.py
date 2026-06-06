import logging
import json
from typing import Dict, Any, Union
from fastapi import FastAPI, Request, Response
from fastapi.responses import StreamingResponse
import httpx
from cost_guard.proxy.models import (
    AnthropicRequest, OpenAIRequest, 
    AnthropicResponse, OpenAIResponse,
    Message
)
from cost_guard.proxy.estimator import estimate_request_cost


# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="AI Cost Guard", version="0.1.0")

# Provider endpoints
PROVIDER_ENDPOINTS = {
    "anthropic": "https://api.anthropic.com/v1/messages",
    "openai": "https://api.openai.com/v1/chat/completions",
}


def detect_provider(model: str) -> str:
    """Detect which provider to use based on model name."""
    if model.startswith("claude") or model.startswith("anthropic"):
        return "anthropic"
    else:
        return "openai"


def get_provider_headers(provider: str, api_key: str = None) -> Dict[str, str]:
    """Get appropriate headers for the provider."""
    if provider == "anthropic":
        return {
            "x-api-key": api_key or "",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
    else:  # openai
        return {
            "authorization": f"Bearer {api_key or ''}",
            "content-type": "application/json",
        }


async def forward_request(
    provider: str, 
    request_data: Dict[str, Any], 
    headers: Dict[str, str]
) -> Union[AnthropicResponse, OpenAIResponse]:
    """Forward request to the actual provider and return response."""
    endpoint = PROVIDER_ENDPOINTS[provider]
    
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            endpoint,
            json=request_data,
            headers=headers
        )
        response.raise_for_status()
        return response.json()


@app.post("/v1/messages")
async def proxy_messages(request: Request):
    """
    Proxy endpoint that accepts requests in both Anthropic and OpenAI formats,
    estimates cost, logs it, and forwards to the appropriate provider.
    """
    # Get the raw request body
    body = await request.json()
    
    # Detect provider based on model
    model = body.get("model", "gpt-4o")
    provider = detect_provider(model)
    
    # Parse messages
    messages_data = body.get("messages", [])
    messages = [Message(**msg) for msg in messages_data]
    
    # Estimate cost
    cost_estimate = estimate_request_cost(messages, model)
    
    # Log the estimate
    logger.info(
        f"Model: {cost_estimate['model']}, "
        f"Estimated Tokens: {cost_estimate['estimated_tokens']}, "
        f"Estimated Cost: ${cost_estimate['estimated_cost_usd']:.6f}"
    )
    
    # Get API key from headers
    headers_dict = dict(request.headers)
    api_key = headers_dict.get("x-api-key") or headers_dict.get("authorization", "").replace("Bearer ", "")
    
    # Get provider-specific headers
    provider_headers = get_provider_headers(provider, api_key)
    
    # Forward request to provider
    try:
        response_data = await forward_request(provider, body, provider_headers)
        
        # Return the exact response format from the provider
        return Response(
            content=json.dumps(response_data),
            status_code=200,
            media_type="application/json"
        )
    except httpx.HTTPStatusError as e:
        logger.error(f"Provider error: {e.response.status_code} - {e.response.text}")
        return Response(
            content=e.response.text,
            status_code=e.response.status_code,
            media_type="application/json"
        )
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        return Response(
            content=json.dumps({"error": str(e)}),
            status_code=500,
            media_type="application/json"
        )


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}
