# ArcanumFleet x402 Triage Agent — Sentry Agent Tracing

- **Live Web App:** https://arcanumfleet.tech/sentry-agent.html

An open-weight AI agent (`qwen2.5:3b` via OpenAI-compatible Ollama API) instrumented with **Sentry Python SDK `3.1.0` Agent Tracing** (`gen_ai.invoke_agent`, `gen_ai.chat`, `gen_ai.execute_tool`, and `gen_ai.conversation.id`), demonstrating a real **Before vs. After** debugging loop:

| Metric | Before (`--mode buggy`) | After (`--mode fixed`) | Delta |
|---|---:|---:|---:|
| End-to-End Latency | `122.14 s` | `20.14 s` | **-83.5% (6.1x faster)** |
| Prompt Tokens | `2,050` | `281` | **-86.3%** |
| Completion Tokens | `320` | `87` | **-72.8%** |
| Total Tokens | `2,370` | `368` | **-84.5%** |
| Broken Tool Calls | `1` (`HTTP 404`) | `0` | **-100%** |
| Redundant Tool Calls | `1` | `0` (`cache.hit=True`) | **-100%** |

## Quickstart

```bash
python3 -m venv .venv
.venv/bin/pip install sentry-sdk openai

# Run Before (buggy) and After (fixed) against local Ollama (or any OpenAI-compatible endpoint):
SENTRY_DSN="https://<your-dsn>" OPENAI_BASE_URL="http://127.0.0.1:11434/v1" OLLAMA_MODEL="qwen2.5:3b" .venv/bin/python agent.py --mode buggy
SENTRY_DSN="https://<your-dsn>" OPENAI_BASE_URL="http://127.0.0.1:11434/v1" OLLAMA_MODEL="qwen2.5:3b" .venv/bin/python agent.py --mode fixed
```

## Sentry Agent Tracing Screenshots

1. `docs/screenshots/01_ai_agents_overview.png` — **Dashboards → AI Agents Overview**
2. `docs/screenshots/02_traces_before_vs_after.png` — **Explore → Traces (`2.04min` vs `20.14s`)**
3. `docs/screenshots/03_agent_activity_ai_spans.png` — **Agent Activity / AI Spans Waterfall**
4. `docs/screenshots/04_conversations_view.png` — **Conversations View**
5. `docs/screenshots/05_issue_404_trace_link.png` — **Linked HTTP 404 Tool Issue**
