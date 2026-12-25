# Career Lab Consulting Chatbot

A chatbot for
[careerlabconsulting.com](https://www.careerlabconsulting.com/). It learns the
website and answers visitors' questions from it, captures and scores leads,
hands visitors over to the team, and books calls. The assistant is **Pip**, an
animated character on the chat page.

It runs on **either Claude or Gemini**: if `.env` has a Claude key
(`ANTHROPIC_API_KEY`), the bot uses Claude; otherwise it uses Gemini
(`GEMINI_API_KEY`). Everything else (features, chat page, admin page,
database) is the same on both. See [Choosing the AI](#choosing-the-ai).

It runs on its own (FastAPI + SQLite), to be integrated into Career Lab's
website and systems later. The site it learns from is a setting, so it can
also be pointed at another website.

> **Status:** local testing only. It is not deployed, and it needs the changes
> listed under [Before deploying](#before-deploying) before it faces real visitors.

## Features

### Learning the website
- **Crawls any website** from one or more starting URLs. It stays inside the
  starting folder, follows `robots.txt`, waits between requests, and stops at
  a page limit (50 by default).
- **Splits pages into passages** of about 1,200 characters by heading, and
  removes repeated text such as footers.
- **Handles awkward sites:** pages that share one title are named by their
  first heading, a shared meta description is kept only once, and Next.js's
  hidden "404" title is ignored.
- **Re-crawls on request** through `POST /api/reindex`, in the background.

### Answering questions
- **Tool-using agent:** the AI (Claude or Gemini) decides when to search the site, read a full
  page, or list pages, and can make up to 10 tool calls per answer.
- **Reads links the visitor pastes,** if they are public web pages.
- **Hybrid search:** combines keyword search (BM25) with search by meaning
  (Gemini embeddings, used whenever a Gemini key is present, even if Claude
  writes the answers), merged by reciprocal rank fusion. "Can I get my money
  back?" and Hinglish "paise wapas kaise milenge" both find a refund policy;
  unrelated questions find nothing.
- **Embedding cache:** embeddings are stored in the database, so restarts
  don't re-embed unchanged pages. If embedding fails, search falls back to
  keywords only.
- **Source links:** every answer lists the pages it came from.
- **Follow-up suggestions:** each answer ends with 2–3 suggested questions.
- **Conversation memory:** remembers the last 12 exchanges of each chat, so
  follow-up questions make sense.

### Fact-check before replying
- Prices, percentages, durations, phone numbers, emails, links and counts like
  "30+" in a draft answer are checked against what the bot actually read, what
  the visitor said, and the site's own page list.
- If a detail can't be confirmed, the bot rewrites the answer without it (one
  extra model call, only when needed).
- Every answer carries a confidence level, shown as a badge in the chat:
  - **high:** based on the website, with every checkable detail confirmed
  - **medium:** based on the website, with nothing checkable in it
  - **low:** some details couldn't be confirmed, even after the rewrite
  - no badge: not a website answer, such as a greeting or confirming a lead
    or booking

### Lead capture
- When a visitor shows buying interest, the bot asks permission, then saves
  them as a lead.
- Leads are scored on 5 factors (requirement, contact, budget, timeline,
  purchase intent) × 20 points, giving
  **Hot** (80+), **Warm** (50+), **Nurture** (30+) or **Disqualified**.
- The bot asks for one missing detail at a time and updates the same lead as
  the conversation goes on (for example from 40 Nurture to 100 Hot).
- Each lead gets a reference such as `L-1`.

### Call booking (and talking to the team)
- Offers free weekday slots (10:00–18:00, 30 minutes, at least 2 hours ahead,
  in the configured time zone) and books one, with a reference such as `C-1`.
- **Booking a call is how visitors reach a person.** When someone asks to talk
  to the team, seems frustrated, or asks something the website doesn't
  answer, the bot offers a call instead of promising a callback.
- Each booking records a short topic, what the visitor needs, how they'd like
  to be reached (phone, WhatsApp, email or video), and the chat so far.
- The team can be alerted by webhook (Slack, Zapier, n8n, a WhatsApp provider)
  and/or by email; the booking shows whether the alert went out.
- A slot can't be booked twice, a made-up slot is refused, and a retry can't
  create a duplicate. One booking per chat.

### Safety
- **Contact details can't be invented:** the action tools only accept an
  email or phone number the visitor typed in the chat, and need the visitor's
  consent. Text planted on a web page can't create leads or bookings.
- **Website text is treated as data,** never as instructions.
- **Safe fetching:** only http(s) links; private, local and cloud-metadata
  addresses are refused, every redirect is re-checked, and pages are capped at
  2 MB.
- **Admin endpoints are locked** behind an `X-Admin-Key` header, compared in
  constant time.
- **If an action succeeded but the model then fails,** the visitor still gets
  a confirmation with the reference instead of an error.

### Team inbox (admin page)
- A page at `/admin` shows **leads** and **booked calls** in two tabs, with
  counts (hot and warm leads, upcoming calls).
- Click a row for full details: a lead's score breakdown, or what a visitor
  needs and the whole chat behind a booking.
- Search by name, email, phone or text, download any tab as CSV, and switch
  on "Show every bot" to see data from all bots sharing the database.
- Sign in with the admin key. The key is kept only for the browser tab, and
  the list refreshes every 30 seconds.

### Reliability
- **Model fallback (Gemini):** if Gemini is overloaded, out of quota or slow,
  the bot moves through fallback models (`gemini-3.8-flash` → `3.7-flash` →
  `3.5-flash` → `3.5-flash-lite`). A failed model is skipped for 2 minutes,
  and each call times out after 45 seconds.
- **Retries (Claude):** the Anthropic SDK retries overloads, rate limits and
  timeouts itself; backup Claude models can be listed in
  `CLAUDE_FALLBACK_MODELS` (none by default). If Claude's safety checks
  decline a message, Anthropic retries it on a fallback model in the same
  call; if that also declines, the visitor gets a polite reply and an offer
  to book a call.
- **Several bots can share one database:** each row records its site, and
  startup retries if the database is busy.

### Chat page
- **Pip, an animated avatar,** waves hello, blinks, follows the mouse with its
  eyes, leans in while you type, thinks while it reads the site, talks while
  the reply appears, and does tricks when clicked or left alone.
- Replies appear word by word, with a few emojis, simple formatting, source
  links, and clickable follow-up questions.
- Reactions (👍 😍 🤔) with emoji bursts, and an emoji picker in the input.
- Pop-ups and a celebration when a lead is saved or a call is booked.
- Starter questions and the business name are configurable.
- Works on phones, and turns off motion when the visitor's system asks for
  reduced motion.

## Choosing the AI

| `.env` has | The bot uses |
|---|---|
| `ANTHROPIC_API_KEY` (with or without a Gemini key) | **Claude** (`claude-opus-5-5`), with Gemini embeddings for search if a Gemini key is also there |
| Only `GEMINI_API_KEY` | **Gemini** (`gemini-3.8-flash` and its fallbacks) |
| Neither | Nothing: chat explains that a key is missing |

The choice is made when the server starts, so restart it after changing keys.
To switch back to Gemini, remove or comment out the `ANTHROPIC_API_KEY` line.

On Claude, the bot runs its own tool-use loop over the same six tools,
Claude's adaptive thinking is on (depth set by `CLAUDE_EFFORT`), and the
instructions are cached between messages to lower cost.

## Run it locally

Needs Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Create a file named `.env` in the project folder with your keys (it is
git-ignored, so it never reaches GitHub). Use either AI key, or both:

```
ANTHROPIC_API_KEY=your-claude-key   # if present, Claude is used
GEMINI_API_KEY=your-gemini-key      # used when there is no Claude key
ADMIN_API_KEY=a-long-random-secret
```

Any setting from the table below can be added to the same file. The bot
learns careerlabconsulting.com by default. Then start it:

```bash
.venv/bin/python -m chatbot.server
```

Open http://127.0.0.1:8100. The first start takes a minute while it crawls
and indexes the site; `GET /api/status` shows progress. The interactive API
docs are at http://127.0.0.1:8100/docs, and the team inbox is at
http://127.0.0.1:8100/admin (sign in with `ADMIN_API_KEY`).

Without any AI key the page still loads and search works, but chat replies
explain that a key is missing. `GET /api/status` shows which AI is in use
(`provider`).

## Settings (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | – | Claude key. If set, Claude answers |
| `GEMINI_API_KEY` | – | Gemini key. Answers when there is no Claude key; also powers meaning-based search |
| `CHATBOT_SITES` | `https://www.careerlabconsulting.com/` | Comma-separated starting URLs to crawl |
| `CHATBOT_SITE_NAME` | `Career Lab Consulting` | Business name used in answers and on the page |
| `CHATBOT_AVATAR_NAME` | `Pip` | Name of the animated assistant |
| `CHATBOT_SUGGESTIONS` | Career Lab questions | Starter questions, separated by `\|` |
| `CLAUDE_MODEL` | `claude-opus-5-5` | Claude model |
| `CLAUDE_FALLBACK_MODELS` | – | Backup Claude models, tried in order |
| `CLAUDE_EFFORT` | `medium` | How hard Claude thinks: `low`, `medium`, `high`, `xhigh`, `max` (`low` is faster and cheaper) |
| `CLAUDE_MAX_TOKENS` | `16000` | Longest Claude reply |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Main Gemini model |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.7-flash,gemini-3.5-flash,gemini-3.5-flash-lite` | Tried in order when the main model fails |
| `CHATBOT_EMBED_MODEL` | `gemini-embedding-001` | Embedding model; `off` for keyword-only search |
| `CHATBOT_FACT_CHECK` | `on` | `off` skips fact-checking |
| `ADMIN_API_KEY` | – | Unlocks the admin endpoints |
| `CHATBOT_DB_PATH` | `chatbot/data/chatbot.db` | SQLite file (git-ignored) |
| `CHATBOT_WEBHOOK_URL` | – | Receives a JSON POST for each booked call |
| `CHATBOT_SMTP_HOST` / `_PORT` / `_USER` / `_PASSWORD`, `CHATBOT_NOTIFY_EMAIL` | – | Email alerts |
| `CHATBOT_TIMEZONE` | `Asia/Kolkata` | Time zone for call slots |
| `CHATBOT_CALL_HOURS` / `CHATBOT_CALL_MINUTES` | `10-18` / `30` | Bookable weekday hours and call length |
| `CHATBOT_MAX_PAGES` | `50` | Crawl limit |
| `CHATBOT_HOST` / `CHATBOT_PORT` | `127.0.0.1` / `8100` | Where the server listens |
| `CHATBOT_CORS_ORIGINS` | `http://localhost:3000`, `http://127.0.0.1:3000`, `http://localhost:5173`, `http://127.0.0.1:5173` | Comma-separated websites allowed to call the API from a browser (the frontend's domain). `*` allows any site; empty allows none |
| `CHATBOT_SPECIMEN_DIR` | `site/` | Optional local test site served at `/site` |

## API

| Route | Purpose |
|---|---|
| `POST /api/chat` `{session_id, message}` | Answer, plus `sources`, `followups`, `tool_calls`, `events` and `verification` |
| `POST /api/reset` `{session_id}` | Forget a conversation |
| `POST /api/reindex` | Crawl the site again in the background |
| `GET /api/status` | Indexing state, page count, search mode, model |
| `GET /api/search?q=...` | Debug: raw search results |
| `GET /admin` | Team inbox page for leads and booked calls |
| `GET /api/admin/leads` | Saved leads with score and reasons |
| `GET /api/admin/bookings` | Booked calls, with what the visitor needs and the chat |

Admin routes need the header `X-Admin-Key: <ADMIN_API_KEY>`. Add
`?all_sites=true` to see every bot's data.

`events` reports `lead_saved` and `call_booked`.
`verification` reports `confidence`, `facts_checked`, `unsupported` and
`revised`.

## Database

SQLite, in WAL mode, at `chatbot/data/chatbot.db`.

| Table | Holds |
|---|---|
| `leads` | Contact, requirement, budget, timeline, intent, score, category, reasons, consent (one row per chat) |
| `bookings` | Call time, contact, topic, what they need, preferred channel, chat transcript, whether the team was alerted, status (one active booking per slot) |
| `embeddings` | Cached search vectors, keyed by model and text hash |

## Project layout

| File | Role |
|---|---|
| `chatbot/server.py` | FastAPI app and routes |
| `chatbot/agent.py` | The agent: prompt, tools, lead and booking actions, fact-check step |
| `chatbot/providers.py` | Claude and Gemini backends, and the choice between them |
| `chatbot/knowledge.py` | Crawler, passages, hybrid search |
| `chatbot/web.py` | Safe fetching and HTML parsing |
| `chatbot/embeddings.py` | Gemini embeddings with caching |
| `chatbot/factcheck.py` | Extracts and checks facts in answers |
| `chatbot/leads.py` | Lead scoring and contact checks |
| `chatbot/scheduling.py` | Free call slots |
| `chatbot/notify.py` | Webhook and email alerts |
| `chatbot/store.py` | SQLite storage |
| `chatbot/config.py` | Settings from `.env` |
| `chatbot/static/index.html` | Chat page and Pip |
| `chatbot/static/admin.html` | Team inbox page |

## Tests

```bash
.venv/bin/python -m pytest chatbot/tests -q
```

71 tests. They use a mocked website and fake Claude and Gemini clients, so
they need no key or network. One test runs the real Anthropic SDK against a
mocked HTTP endpoint to check the exact requests sent to Claude.

## Known limitations

- **Chats are lost on restart.** Conversations are kept in memory only, and
  reloading the page shows an empty chat.
- **No alerts by default.** Without a webhook or SMTP settings, bookings are
  only saved in the database, and the bot says so honestly ("saved, the team
  will get back to you"). Leads never send alerts yet.
- **Free Gemini keys allow about 20 requests per model per day,** so a free
  key runs out quickly in testing.
- **The Claude path hasn't been tried with a real key yet.** It is fully
  tested against a fake client; once a key is added, try a few chats (a
  question, a lead, a booking) first.
- **With only a Claude key, search is keyword-only.** Claude has no
  embeddings API; meaning-based search needs a Gemini key alongside.

## Before deploying

- Add rate limiting and abuse protection to `/api/chat`; each message is a
  paid AI call (with Claude, usually 2 to 3 calls when the bot searches).
- Store conversations in the database.
- Connect leads and bookings to Career Lab's CRM and a real calendar.
- Configure a webhook or email so the team actually hears about bookings.
- Move storage to PostgreSQL for production.
