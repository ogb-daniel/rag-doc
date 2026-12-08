# @raygust/sdk

Official zero-dependency TypeScript/JavaScript SDK for the **Raygust** Multi-LLM RAG Platform. Built on native `fetch` for Node 18+, Next.js, Cloudflare Workers, Deno, and browsers.

## Installation

```bash
npm install @raygust/sdk
```

## Quick Start

```typescript
import { RaygustClient } from "@raygust/sdk";

// Reads RAYGUST_API_KEY from process.env if apiKey is omitted
const client = new RaygustClient({
  apiKey: "sk_your_api_key",
  baseUrl: "https://api.yourplatform.com",
});

// 1. Upload a document
const file = new Blob(["# Refund Policy\n30-day full refund."], {
  type: "text/markdown",
});
const doc = await client.documents.upload(file, "refund-policy.md");

// 2. Ask a RAG-powered question
const answer = await client.chat.send({
  query: "What is our refund policy?",
  useRag: true,
});
console.log(answer.answer);

// 3. Continue the thread
const followUp = await client.chat.send({
  query: "Are there any exceptions?",
  conversationId: answer.conversation_id,
});
console.log(followUp.answer);
```

## Error Handling

```typescript
import { RaygustClient, RateLimitError, AuthenticationError } from "@raygust/sdk";

const client = new RaygustClient({ apiKey: "sk_your_api_key" });

try {
  await client.chat.send({ query: "Hello" });
} catch (err) {
  if (err instanceof RateLimitError) {
    console.error(`Rate limited. Retry after ${err.retryAfter}s`);
  } else if (err instanceof AuthenticationError) {
    console.error("Invalid API key");
  }
}
```

## Building & Publishing to npm

```bash
cd sdks/typescript
npm install
npm run typecheck
npm run test
npm run build
npm publish --access public
```
