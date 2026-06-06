import json
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

from cost_guard.config import AppConfig
from cost_guard.projects import create_project
from cost_guard.proxy.estimator import estimate_request_cost
from cost_guard.proxy.models import Message
from cost_guard.proxy.server import create_app


def _long_message(token_target: int = 300) -> str:
    return "word " * token_target


def _estimated_cost_exceeds_limit(limit: float) -> bool:
    messages = [Message(role="user", content=_long_message())]
    estimate = estimate_request_cost(messages, "gpt-4o")
    return estimate["estimated_cost_usd"] > limit


@pytest.fixture(scope="module")
def e2e_server(tmp_path_factory):
    assert _estimated_cost_exceeds_limit(0.001), (
        "Test message must exceed $0.001 estimated cost"
    )

    tmp_dir = tmp_path_factory.mktemp("e2e")
    db_path = tmp_dir / "test.db"

    config = AppConfig(
        db_path=str(db_path),
        default_project="e2e-test",
        projects=[],
    )
    create_project(str(db_path), "e2e-test", daily_limit_usd=0.001, monthly_limit_usd=1.0)

    app = create_app(config)
    port = 8765
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            response = httpx.get(f"{base_url}/health", timeout=1.0)
            if response.status_code == 200:
                break
        except httpx.RequestError:
            time.sleep(0.1)
    else:
        pytest.fail("E2E server failed to start")

    yield base_url

    server.should_exit = True
    thread.join(timeout=15)


def _post_budget_request(base_url: str) -> httpx.Response:
    payload = {
        "model": "gpt-4o",
        "messages": [{"role": "user", "content": _long_message()}],
    }
    return httpx.post(
        f"{base_url}/v1/messages",
        headers={
            "Content-Type": "application/json",
            "X-Project-Name": "e2e-test",
        },
        json=payload,
        timeout=10.0,
    )


def test_budget_blocks_request_with_429(e2e_server):
    response = _post_budget_request(e2e_server)
    assert response.status_code == 429
    body = response.json()
    assert body["error"] == "budget_exceeded"
    assert body["project"] == "e2e-test"
    assert "daily_spend" in body
    assert "limit" in body
    assert body["limit"] == pytest.approx(0.001)


def test_second_blocked_request_returns_consistent_error_body(e2e_server):
    first = _post_budget_request(e2e_server)
    second = _post_budget_request(e2e_server)

    assert first.status_code == 429
    assert second.status_code == 429

    first_body = first.json()
    second_body = second.json()

    assert second_body == first_body
    assert second_body["error"] == "budget_exceeded"
    assert second_body["project"] == "e2e-test"
    assert second_body["limit"] == pytest.approx(0.001)
    assert isinstance(second_body["daily_spend"], (int, float))
