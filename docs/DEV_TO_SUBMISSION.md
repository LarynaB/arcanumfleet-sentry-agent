---
title: "Debugging an Open-Weight x402 AI Agent with Sentry Agent Tracing: 6.1x Faster & 84.5% Fewer Tokens"
published: true
tags: devchallenge, sentrychallenge, ai, python
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

## What I Built

**ArcanumFleet x402 Triage Agent** is a Python AI agent that queries live public **ArcanumFleet x402** discovery, market pulse, and security audit endpoints and synthesizes an operator status brief. It runs on an **open-weight local model** (`qwen2.5:3b` via Ollama's OpenAI-compatible API, `$0` inference cost) and is instrumented end-to-end with **Sentry Python SDK `3.1.0` Agent Tracing**.

## Demo

- **Live Interactive Web App:** https://arcanumfleet.tech/sentry-agent.html
- **Live x402 Endpoints Used by the Agent:** https://arcanumfleet.tech/x402
- **GitHub Repo (Agent + Screenshots):** https://github.com/LarynaB/arcanumfleet-sentry-agent

## Code

The full single-file agent (`agent.py`) with reproducible `--mode buggy` and `--mode fixed` runs is open-source here:
https://github.com/LarynaB/arcanumfleet-sentry-agent

## How I Traced My Agent with Sentry

I initialized **Sentry Python SDK `3.1.0`** with `traces_sample_rate=1.0` and `data_collection={"gen_ai": {"inputs": True, "outputs": True}}`:

```python
sentry_sdk.init(
    dsn=os.environ["SENTRY_DSN"],
    traces_sample_rate=1.0,
    data_collection={"gen_ai": {"inputs": True, "outputs": True}},
    release="arcanumfleet-x402-agent@1.0.0",
)
```

Each agent run wraps its lifecycle in OpenTelemetry-style `gen_ai.*` spans:
- **Agent span:** `sentry.op="gen_ai.invoke_agent"` with `gen_ai.agent.name="arcanumfleet-x402-triage"` and `gen_ai.conversation.id` (which groups runs in Sentry's **Conversations** view).
- **Tool spans:** `sentry.op="gen_ai.execute_tool"` with `gen_ai.tool.name`, `gen_ai.tool.input`, `gen_ai.tool.output`, and `cache.hit` attributes.
- **Model spans:** `gen_ai.chat` auto-instrumented via Sentry's OpenAI integration against `qwen2.5:3b`, automatically capturing prompt tokens, completion tokens, model name, and latency.

## What the Traces Showed

### 1. How the Agent Performed (Before vs. After)

| Metric | Before (`--mode buggy`, `b5fa90fa`) | After (`--mode fixed`, `b202a50a`) | Improvement |
|---|---:|---:|---:|
| **End-to-End Latency** | **122.14 s (`2.04 min`)** | **20.14 s** | **-83.5% (6.1x faster)** |
| **Prompt Tokens** | **2,050** | **281** | **-86.3%** |
| **Completion Tokens** | **320** | **87** | **-72.8%** |
| **Total Tokens** | **2,370** | **368** | **-84.5%** |
| **Broken Tool Calls** | **1 (`HTTP 404`)** | **0** | **100% eliminated** |
| **Redundant Tool Fetches** | **1** | **0 (`cache.hit=True`)** | **100% eliminated** |
| **Inference Cost** | **$0.00 (local `qwen2.5:3b`)** | **$0.00 (local `qwen2.5:3b`)** | **Open-weight** |

### 2. What Went Wrong

Inspecting **Dashboards → AI Agents**, **Traces → AI Spans**, and **Issues** immediately exposed three real problems in `--mode buggy`:
1. **Broken Tool Call (`HTTP 404`):** `fetch_x402_endpoint(nonexistent_endpoint)` constructed a raw URL without allowlist validation, throwing `HTTPError: HTTP Error 404: Not Found` (`ARCANUMFLEET-X402-AGENT-3`, linked directly to trace `b5fa90fadd434ba9911f5ed79427fef8` at `agent.py:90`).
2. **Wasted Tokens from Unpruned Tool Payloads:** Dumping raw JSON from all endpoints (plus the error payload) inflated the prompt to **2,050 input tokens** (`2,370` total), pushing local CPU inference to **2.04 minutes**.
3. **Redundant Network Tool Call:** The agent re-fetched `discovery` a second time in the same turn with no caching.

### 3. How I Fixed It

In `--mode fixed`:
1. Added strict **endpoint allowlist validation** inside `fetch_x402_tool` so invalid endpoints return a structured validation message without hitting the network (`0` exceptions).
2. Added **compact JSON projection** (keeping only top-level keys, `status`, `x402Version`, and `safe` flags) and tightened the system/user prompt, cutting prompt tokens from **2,050 → 281** (-86.3%).
3. Added **in-memory per-session tool caching** (`cache.hit=True` on the span), eliminating redundant round-trips and dropping end-to-end latency from **122.14s → 20.14s** (6.1x faster).

## Traces and Screenshots

### 1. Dashboards → AI Agents Overview (`qwen2.5:3b`, 2,738 tokens, 14 tool calls)
![Sentry AI Agents Overview](https://raw.githubusercontent.com/LarynaB/arcanumfleet-sentry-agent/main/docs/screenshots/01_ai_agents_overview.png)

### 2. Explore → Traces: Before (`2.04min`, 21 spans) vs. After (`20.14s`, 18 spans)
![Sentry Traces Before vs After](https://raw.githubusercontent.com/LarynaB/arcanumfleet-sentry-agent/main/docs/screenshots/02_traces_before_vs_after.png)

### 3. Agent Activity / AI Spans Waterfall (Broken Tool Call in Red + 2.3K Token LLM Span)
![Sentry Agent Activity AI Spans](https://raw.githubusercontent.com/LarynaB/arcanumfleet-sentry-agent/main/docs/screenshots/03_agent_activity_ai_spans.png)

## Bonus: Conversations View & Linked Broken Tool Issue

- **Conversations View:** Grouping runs via `gen_ai.conversation.id` let us compare `arcanum-x402-buggy-8dec72b7` and `arcanum-x402-fixed-56a812e7` side-by-side in **Explore → Agents (Conversations)**.
![Sentry Conversations View](https://raw.githubusercontent.com/LarynaB/arcanumfleet-sentry-agent/main/docs/screenshots/04_conversations_view.png)

- **Broken Tool Call Linked to Trace:** Sentry automatically linked `ARCANUMFLEET-X402-AGENT-3` (`HTTP Error 404: Not Found` at `agent.py:90`) directly to trace `b5fa90fadd434ba9911f5ed79427fef8`, making root-cause triage instant.
![Sentry Issue 404 Trace Link](https://raw.githubusercontent.com/LarynaB/arcanumfleet-sentry-agent/main/docs/screenshots/05_issue_404_trace_link.png)
