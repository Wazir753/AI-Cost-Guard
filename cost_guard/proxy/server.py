import logging
import json
import os
from pathlib import Path
from typing import Dict, Any
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import httpx
from cost_guard.config import AppConfig, load_config, init_database
from cost_guard.dashboard.alerts import AlertManager
from cost_guard.dashboard.router import create_dashboard_router
from cost_guard.engine.budget import BudgetEngine
from cost_guard.engine.tracker import SpendTracker
from cost_guard.proxy.models import Message
from cost_guard.proxy.estimator import estimate_request_cost, estimate_cost


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

PROVIDER_ENDPOINTS = {
    "anthropic": "https://api.anthropic.com/v1/messages",
    "openai": "https://api.openai.com/v1/chat/completions",
}


def detect_provider(model: str) -> str:
    if model.startswith("claude") or model.startswith("anthropic"):
        return "anthropic"
    return "openai"


def get_provider_headers(provider: str, api_key: str | None = None) -> Dict[str, str]:
    if provider == "anthropic":
        return {
            "x-api-key": api_key or os.environ.get("ANTHROPIC_API_KEY", ""),
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
    return {
        "authorization": f"Bearer {api_key or os.environ.get('OPENAI_API_KEY', '')}",
        "content-type": "application/json",
    }


def extract_usage(response_data: dict, provider: str) -> tuple[int, int]:
    usage = response_data.get("usage", {})
    if provider == "anthropic":
        return usage.get("input_tokens", 0), usage.get("output_tokens", 0)
    return usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)


async def forward_request(
    provider: str,
    request_data: Dict[str, Any],
    headers: Dict[str, str],
) -> dict:
    endpoint = PROVIDER_ENDPOINTS[provider]
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(endpoint, json=request_data, headers=headers)
        response.raise_for_status()
        return response.json()


def create_app(config: AppConfig | None = None) -> FastAPI:
    """Build the FastAPI application with the given configuration."""
    app_config = config or load_config()
    session_factory = init_database(app_config)
    budget_engine = BudgetEngine(session_factory)
    spend_tracker = SpendTracker(session_factory)
    alert_manager = AlertManager(session_factory, budget_engine)

    app = FastAPI(title="AI Cost Guard", version="0.1.0")
    app.state.config = app_config
    app.state.budget_engine = budget_engine
    app.state.spend_tracker = spend_tracker
    app.state.alert_manager = alert_manager
    app.state.session_factory = session_factory

    app.include_router(create_dashboard_router(session_factory, budget_engine))
    static_dir = Path(__file__).resolve().parent.parent / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/")
    async def dashboard_home():
        return FileResponse(static_dir / "index.html")

    @app.get("/health")
    async def health_check():
        return {"status": "healthy"}

    @app.post("/v1/messages")
    async def proxy_messages(request: Request):
        body = await request.json()
        model = body.get("model", "gpt-4o")
        provider = detect_provider(model)
        messages = [Message(**msg) for msg in body.get("messages", [])]
        cost_estimate = estimate_request_cost(messages, model)

        logger.info(
            "Model: %s, Estimated Tokens: %s, Estimated Cost: $%.6f",
            cost_estimate["model"],
            cost_estimate["estimated_tokens"],
            cost_estimate["estimated_cost_usd"],
        )

        project_name = request.headers.get(
            "x-project-name", app_config.default_project
        )
        project = budget_engine.get_project_by_name(project_name)
        if project is None:
            return Response(
                content=json.dumps(
                    {
                        "error": "unknown_project",
                        "message": "Project not found. Set X-Project-Name header.",
                    }
                ),
                status_code=400,
                media_type="application/json",
            )

        if not budget_engine.check(
            project.id, cost_estimate["estimated_cost_usd"]
        ):
            error_body = budget_engine.exceeded_limit_info(
                project.id, cost_estimate["estimated_cost_usd"]
            )
            logger.warning(
                "Budget exceeded for project %s: %s", project.name, error_body
            )
            await spend_tracker.record(
                project_id=project.id,
                model=model,
                tokens=cost_estimate["estimated_tokens"],
                cost=0.0,
                status="blocked",
            )
            await alert_manager.check_thresholds(project.id)
            return Response(
                content=json.dumps(error_body),
                status_code=429,
                media_type="application/json",
            )

        headers_dict = dict(request.headers)
        api_key = headers_dict.get("x-api-key") or headers_dict.get(
            "authorization", ""
        ).replace("Bearer ", "")

        provider_headers = get_provider_headers(provider, api_key or None)

        try:
            response_data = await forward_request(
                provider, body, provider_headers
            )
            input_tokens, output_tokens = extract_usage(response_data, provider)
            total_tokens = input_tokens + output_tokens
            actual_cost = estimate_cost(model, total_tokens)

            await spend_tracker.record(
                project_id=project.id,
                model=model,
                tokens=total_tokens,
                cost=actual_cost,
            )
            await alert_manager.check_thresholds(project.id)

            logger.info(
                "Recorded spend for %s: %s tokens, $%.6f",
                project.name,
                total_tokens,
                actual_cost,
            )
            return Response(
                content=json.dumps(response_data),
                status_code=200,
                media_type="application/json",
            )
        except httpx.HTTPStatusError as e:
            logger.error(
                "Provider error: %s - %s", e.response.status_code, e.response.text
            )
            return Response(
                content=e.response.text,
                status_code=e.response.status_code,
                media_type="application/json",
            )
        except Exception as e:
            logger.error("Unexpected error: %s", str(e))
            return Response(
                content=json.dumps({"error": str(e)}),
                status_code=500,
                media_type="application/json",
            )

    return app


app = create_app()
