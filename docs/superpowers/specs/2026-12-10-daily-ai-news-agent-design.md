# Daily AI News Agent Design

## Goal

Build a Python web application that lets a user create a news subscription, run an LLM-directed agent, and browse generated briefings. A scheduler triggers the same agent path every day without using a separate hard-coded pipeline.

## Product Scope

- User identity: display name and optional email.
- Preferences: topics, keywords, daily run time, timezone, enabled state.
- Delivery: email, webhook, or both. A run can still be saved locally when delivery credentials are absent.
- History: generated briefing content, sources, timestamps, status, and tool trace.
- Frontend: one page for subscription management, manual run, and briefing history.

## Architecture

```text
Browser -> FastAPI -> SQLite subscription/history store
                    |
                    +-> Scheduler -> AgentRunner -> LLM
                                         |
                                         +-> Tool registry
                                             |- list_dir
                                             |- read_file
                                             |- search_content
                                             |- write_file
                                             |- bash
                                             |- list_news_sources
                                             |- fetch_rss
                                             |- search_news
                                             |- save_briefing
                                             |- send_notification
```

## LLM-Directed Loop

`AgentRunner` sends the task and JSON tool schemas to an OpenAI-compatible chat model. It appends each tool result as a tool message and calls the model again. The loop terminates when the model returns a final answer or the configured safety limit is reached. There is no application-level sequence such as `fetch -> filter -> save -> email`; those choices are represented only in the prompt and tool descriptions.

A fake model is used in tests to verify that tool decisions remain owned by the model loop. The production path requires a configured model endpoint.

## Tool Contract

The five required project tools are:

- `list_dir(path)`
- `read_file(path)`
- `search_content(keyword, dir)`
- `write_file(path, content)`
- `bash(command)`

Additional domain tools are `list_news_sources`, `fetch_rss`, `search_news`, `save_briefing`, and `send_notification`. File operations are confined to `WORKSPACE_ROOT`. Shell execution is configurable, time-limited, logged, and runs inside the same root.

## Persistence

SQLite tables:

- `subscriptions`: identity, preferences, schedule, delivery settings, active flag.
- `briefings`: title, summary, markdown body, sources JSON, status, created time, and agent trace JSON.

SQLite is used through short-lived connections to keep local setup and deployment simple.

## Scheduling

APScheduler creates one cron job per active subscription. Creating or updating a subscription reschedules its job. The scheduler and the manual run endpoint invoke the same `run_subscription` service.

## Error Handling

- Tool failures are returned to the model as structured errors so it can adapt.
- A failed run is persisted with an error status when possible.
- Delivery failures do not delete a saved briefing.
- API validation rejects malformed preferences and unsafe schedules.
- Missing model configuration returns a clear API error for manual runs.

## Testing

- Tool security and search behavior.
- Agent loop with a scripted fake LLM that emits multiple tool calls.
- Repository CRUD and history lookup.
- API smoke tests and scheduler-free application startup.
