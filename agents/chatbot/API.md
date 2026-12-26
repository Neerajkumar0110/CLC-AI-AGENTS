# Chatbot API

Answers website visitors' questions, saves leads and books calls.

| | |
|---|---|
| Local base URL | `http://127.0.0.1:8100` |
| Live base URL | To be added after deployment |
| Interactive docs | `<base URL>/docs` |

Keep the base URL in an environment variable in the frontend repo, so that moving from local to live is a one-line change.

## Send a message

`POST /api/chat`

```json
{
  "session_id": "3f0c2c1e-8d55-4a0b-9a39-0d6c1f6b7a11",
  "message": "What services do you offer?"
}
```

| Field | Notes |
|---|---|
| `session_id` | One per visitor chat. Create it with `crypto.randomUUID()` and send the same value with every message in that chat. |
| `message` | The visitor's text. |

### Response

```json
{
  "reply": "Hello! Here is what we offer...",
  "model": "gemini-3.5-flash",
  "followups": ["How do I book a call with the team?"],
  "sources": [
    { "url": "https://www.careerlabconsulting.com/about", "title": "Engineering The Future" }
  ],
  "tool_calls": [{ "tool": "search_website", "query": "services" }],
  "events": [],
  "verification": {
    "confidence": "medium",
    "facts_checked": 0,
    "unsupported": [],
    "revised": false
  }
}
```

| Field | How to use it |
|---|---|
| `reply` | The answer, in Markdown. Render it with a Markdown component and keep raw HTML disabled. |
| `followups` | Up to 3 suggested questions. Show them as buttons that send the text as the next message. May be empty. |
| `sources` | Website pages the bot used. May be empty. |
| `events` | Actions taken during this reply. See below. |
| `verification.confidence` | `high`, `medium` or `low`. It may be absent or empty when the reply is not a website answer, such as a greeting. |
| `model`, `tool_calls` | For debugging. Do not show them to visitors. |

### Events

| `type` | Meaning | Other fields |
|---|---|---|
| `lead_saved` | The visitor's details were saved | `reference`, such as `L-1` |
| `call_booked` | A call was booked | `reference`, such as `C-1`, and `when` |

## Other endpoints

| Endpoint | Purpose |
|---|---|
| `POST /api/reset` with `{ "session_id": "..." }` | Forget a conversation |
| `GET /api/status` | Whether the bot is ready, plus its display name and starter questions (`state`, `site_name`, `avatar_name`, `suggestions`) |

The bot reads the website when it starts. Wait for `state` to be `"ready"` before relying on its answers.

The `/api/admin/*` endpoints need a secret `X-Admin-Key` header. Never call them from browser code, because the key would be visible to visitors.

## Example

```ts
const BASE_URL = process.env.NEXT_PUBLIC_CHATBOT_API_URL; // Vite: import.meta.env.VITE_CHATBOT_API_URL

export async function sendMessage(sessionId: string, message: string) {
  const res = await fetch(`${BASE_URL}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, message }),
  });
  if (!res.ok) throw new Error(`Chat request failed: ${res.status}`);
  return res.json();
}
```

Replies can take several seconds, so show a typing indicator and disable the send button while waiting.

## Allowed websites (CORS)

By default, browsers can call this API only from `localhost` or `127.0.0.1` on ports 3000 and 5173. To allow another address, add it to `CHATBOT_CORS_ORIGINS` on the API server. Setting this variable replaces the defaults, so list every address that is needed, separated by commas.

## Current limitations

- Conversations are held in memory and are lost when the API restarts.
- There is no rate limiting yet. This must be added before the API is public.
