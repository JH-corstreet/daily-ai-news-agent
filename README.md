# Daily AI News Agent

English | [中文说明](README.zh-CN.md)

A Python web app that generates a personalized AI news briefing every day. The agent uses an OpenAI-compatible model with function calling: the model chooses which tools to run, observes each result, adapts, and stops when the briefing is saved and delivery has been attempted.

## Features

- Subscription profiles with topics, keywords, schedule, timezone, email, and webhook settings.
- LLM-directed function-calling loop built as a LangGraph state graph, up to 14 model turns by default.
- RSS news collection plus optional Tavily search, with Google News RSS as the no-key fallback.
- Email and generic webhook delivery.
- SQLite-backed briefing history and full tool-call trace.
- APScheduler job per active subscription.
- Bilingual English/Chinese single-page frontend for profiles, manual runs, and history.
- Fake-model tests that verify the loop is driven by model tool choices rather than a fixed application pipeline.

## Architecture

```text
Browser
  |
  v
FastAPI API + static SPA
  |
  +--> SQLite: subscriptions, briefings, traces
  |
  +--> APScheduler: one daily cron job per active subscription
          |
          v
      AgentService
          |
          v
      AgentRunner <----> OpenAI-compatible chat model
          |
          v
      ToolRegistry
          |- list_dir
          |- read_file
          |- search_content
          |- write_file
          |- bash
          |- list_news_sources
          |- fetch_rss
          |- search_news
          |- save_briefing
          `- send_notification
```

The loop is a LangGraph state graph in `app/agent/loop.py`: a `model` node asks the model for its next move, a `tools` node executes exactly the calls the model asked for, and a conditional edge decides where to route next (back to tools, back to the model for another turn, or end). No edge hardcodes which tool runs or in what order. `AgentRunner` sends the task and tool JSON schemas to the model, appends results as `role=tool` messages, and asks the model again. The only stopping conditions are a model response with no tool calls or the safety turn limit.

## Quick Start

Python 3.11 or newer is required.

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -e ".[dev]"
copy .env.example .env
```

Set `DEEPSEEK_API_KEY` in `.env`. The default configuration uses `deepseek-chat` through the OpenAI-compatible DeepSeek API.

```bash
uvicorn app.main:app --reload
```

Open http://localhost:8000. On Windows, running pytest may need a direct invocation if the sandbox blocks the system temp directory:

```powershell
python -m pytest -q
python -m ruff check .
```


## Configuration

| Variable               | Purpose                       | Default                     |
| ---------------------- | ----------------------------- | --------------------------- |
| `LLM_PROVIDER`         | `deepseek` or `openai`        | `deepseek`                  |
| `DEEPSEEK_API_KEY`     | DeepSeek API key              | empty                       |
| `DEEPSEEK_BASE_URL`    | DeepSeek API base URL         | `https://api.deepseek.com`  |
| `DEEPSEEK_MODEL`       | DeepSeek chat model           | `deepseek-chat`             |
| `OPENAI_API_KEY`       | Model API key                 | empty                       |
| `OPENAI_BASE_URL`      | OpenAI-compatible base URL    | `https://api.openai.com/v1` |
| `OPENAI_MODEL`         | Function-calling model        | `gpt-4.1-mini`              |
| `AGENT_MAX_STEPS`      | Maximum model/tool turns      | `14`                        |
| `TAVILY_API_KEY`       | Optional news search provider | empty                       |
| `DATABASE_PATH`        | SQLite database file          | `data/app.db`               |
| `WORKSPACE_ROOT`       | Root for file and shell tools | project root                |
| `SCHEDULER_ENABLED`    | Enable daily cron jobs        | `true`                      |
| `BASH_ENABLED`         | Enable the shell tool         | `true`                      |
| `BASH_TIMEOUT_SECONDS` | Shell timeout                 | `20`                        |
| `SMTP_HOST`            | SMTP server                   | empty                       |
| `SMTP_PORT`            | SMTP port                     | `587`                       |
| `SMTP_USERNAME`        | SMTP username                 | empty                       |
| `SMTP_PASSWORD`        | SMTP password                 | empty                       |
| `SMTP_FROM`            | Sender address                | empty                       |
| `SMTP_USE_TLS`         | STARTTLS toggle               | `true`                      |
| `DEFAULT_WEBHOOK_URL`  | Fallback webhook              | empty                       |

Without a model key, subscription management and history still work, but `Run now` returns a clear configuration error.

## Tool Set

Required tools:

```python
list_dir(path)
read_file(path)
search_content(keyword, dir)
write_file(path, content)
bash(command)
```

Domain tools:

```python
list_news_sources()
fetch_rss(feed_url, max_items=12)
search_news(query, max_results=10)
save_briefing(title, summary, markdown, sources)
send_notification(briefing_id, subject, body_html)
```

File operations are constrained to `WORKSPACE_ROOT`. `.git`, `.env*`, the SQLite database, binary files, and path traversal are blocked. The shell tool has a timeout, strips credential-like environment variables, and rejects destructive or secret-reading commands. This is a local safety layer, not an operating-system sandbox.

## News Sources

The default catalog is in `data/news_sources.json`. The model can inspect and expand the source list through tools. Search uses Tavily when `TAVILY_API_KEY` is present; otherwise it queries Google News RSS.

## Delivery

- Email uses SMTP configured through environment variables.
- Webhook sends a JSON POST with `event`, `briefing_id`, `subscription_id`, `subject`, and `html`.
- A profile can select `none`, `email`, `webhook`, or `both`.
- Delivery failures do not remove a saved briefing.

## API

| Method   | Path                                | Description                            |
| -------- | ----------------------------------- | -------------------------------------- |
| `GET`    | `/api/health`                       | Runtime and model configuration status |
| `GET`    | `/api/subscriptions`                | List profiles                          |
| `POST`   | `/api/subscriptions`                | Create a profile                       |
| `PUT`    | `/api/subscriptions/{id}`           | Update a profile                       |
| `DELETE` | `/api/subscriptions/{id}`           | Delete a profile and history           |
| `POST`   | `/api/subscriptions/{id}/run`       | Queue a manual agent run               |
| `GET`    | `/api/subscriptions/{id}/briefings` | Briefing history                       |
| `GET`    | `/api/briefings/{id}`               | Full briefing and tool trace           |

Interactive OpenAPI docs are available at `/docs`.

## Scheduling

APScheduler creates one cron job per active subscription using the subscription's IANA timezone. The scheduler and the manual run endpoint call the same `AgentService.run_new` path, so no separate workflow exists.

## Docker

```bash
copy .env.example .env
docker compose up --build
```

The compose file persists SQLite and generated Markdown files under `./data`.

## Testing

The suite covers:

- SQLite subscription and briefing lifecycle.
- File, search, write, shell, path-escape, and secret protection tools.
- A scripted model that requests multiple tools and then stops.
- A model-driven service run that saves and delivers a briefing.
- FastAPI create, run, history, detail, and delete flow.

The tests use fake chat models and do not make external model or news requests.

## Project Layout

```text
app/
  agent/
    llm.py       OpenAI-compatible chat adapter
    loop.py      Generic function-calling agent loop
    news.py      RSS and search collection
    prompts.py   Agent instructions
    tools.py     Tool registry and implementations
  config.py      Environment configuration
  db.py          SQLite repository
  main.py        FastAPI application and API
  scheduler.py   Daily cron jobs
  service.py     Agent run orchestration
  static/        Single-page frontend
data/
  news_sources.json
tests/
```

## Troubleshooting

- `MODEL_CONNECTION_FAILED`: the backend cannot reach the model endpoint. Check network access, proxy settings, and `DEEPSEEK_BASE_URL`.
- `MODEL_AUTH_FAILED`: the endpoint rejected the credential. Replace `DEEPSEEK_API_KEY` with a valid key for the configured provider.
- A key shown as configured does not guarantee it is valid; validation happens when the agent makes its first model request.
- The language toggle is stored in browser local storage and does not require a page reload.

## Notes

- The app is intentionally small enough to inspect in an interview, while keeping the agent loop, tools, persistence, scheduling, and delivery concerns separated.
- For multi-user production use, add authentication, per-user file namespaces, and a durable job queue before exposing the shell tool.
- The tool trace in each briefing makes model decisions observable and debuggable.

## License

MIT
