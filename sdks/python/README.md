# Raygust Python SDK

Official Python SDK for the **Raygust** Multi-LLM RAG Platform. Provides both synchronous (`RaygustClient`) and asynchronous (`AsyncRaygustClient`) clients with full Pydantic v2 typing.

## Installation

```bash
pip install raygust
```

## Quick Start

```python
from raygust import RaygustClient

# Reads RAYGUST_API_KEY from env if api_key is omitted
with RaygustClient(api_key="sk_your_api_key", base_url="https://api.yourplatform.com") as client:
    # 1. Upload a document to your knowledge base
    doc = client.documents.upload("./company-handbook.pdf")
    print(doc.id, doc.status)

    # 2. Ask a RAG-powered question
    res = client.chat.send("What is our refund policy?")
    print(res.answer)
    print(res.model_used, res.context_injected)

    # 3. Continue the conversation
    follow_up = client.chat.send("Summarize in 2 bullets", conversation_id=res.conversation_id)
    print(follow_up.answer)
```

## Async Usage

```python
import asyncio
from raygust import AsyncRaygustClient

async def main() -> None:
    async with AsyncRaygustClient(api_key="sk_your_api_key", base_url="https://api.yourplatform.com") as client:
        res = await client.chat.send("What does our onboarding guide cover?")
        print(res.answer)

asyncio.run(main())
```

## Error Handling

```python
from raygust import RaygustClient, RateLimitError, AuthenticationError

client = RaygustClient(api_key="sk_your_api_key")
try:
    client.chat.send("Hello")
except RateLimitError as exc:
    print(f"Rate limited. Retry after {exc.retry_after}s")
except AuthenticationError:
    print("Invalid API key")
```

## Publishing to PyPI

```bash
cd sdks/python
pip install build twine
python -m build
twine upload dist/*
```
