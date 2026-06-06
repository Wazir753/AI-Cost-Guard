# AI Cost Guard

A Python proxy server that sits between any backend and an LLM API (OpenAI / Anthropic), intercepts requests, estimates token count + cost BEFORE forwarding, and returns the same response format the original API would.

## Phase 1 Features

- FastAPI server on port 8000 with POST `/v1/messages` endpoint
- Accepts same JSON body format as Anthropic and OpenAI
- Token counting using tiktoken
- Cost estimation with hardcoded price table:
  - gpt-4o: $0.005/1K input tokens
  - claude-sonnet: $0.003/1K input tokens
- Logging of model, estimated_tokens, estimated_cost_usd before forwarding
- Async forwarding to real provider using httpx
- Returns exact same response format as the real provider
- Unit tests for estimator with 12 test cases

## Project Structure

```
cost_guard/
  proxy/
    server.py        # FastAPI app, single POST /v1/messages endpoint
    estimator.py     # token counting using tiktoken
    models.py        # Pydantic request/response models
tests/
  test_estimator.py
main.py
pyproject.toml
```

## Installation

```bash
# Install dependencies
pip install -e .
```

## Usage

### Start the server

```bash
python main.py
```

The server will start on `http://localhost:8000`

### Make requests

Send requests to the proxy endpoint with your API key in the headers:

```bash
curl -X POST http://localhost:8000/v1/messages \
  -H "Content-Type: application/json" \
  -H "x-api-key: YOUR_ANTHROPIC_API_KEY" \
  -d '{
    "model": "claude-sonnet",
    "messages": [
      {"role": "user", "content": "Hello!"}
    ]
  }'
```

Or for OpenAI:

```bash
curl -X POST http://localhost:8000/v1/messages \
  -H "Content-Type: application/json" \
  -H "authorization: Bearer YOUR_OPENAI_API_KEY" \
  -d '{
    "model": "gpt-4o",
    "messages": [
      {"role": "user", "content": "Hello!"}
    ]
  }'
```

The proxy will:
1. Detect the provider based on the model name
2. Estimate token count and cost
3. Log the estimate
4. Forward to the real provider
5. Return the exact response format

## Running Tests

```bash
pytest tests/test_estimator.py
```

## Tech Stack

- Python 3.11+
- FastAPI
- httpx
- tiktoken
- pydantic v2

## Phase 2 (Future)

- Budget checking and enforcement
- Cost tracking and analytics
- Rate limiting
- Multiple provider support with failover
