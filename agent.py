"""ArcanumFleet x402 Triage Agent — Instrumented with Sentry Agent Tracing.

Runs an open-weight model (e.g. Ollama qwen2.5-coder:7b via OpenAI-compatible API)
with live ArcanumFleet x402 tools, emitting full Sentry Agent Tracing spans:
- gen_ai.invoke_agent
- gen_ai.chat (auto-instrumented via sentry-sdk OpenAI integration)
- gen_ai.execute_tool
- gen_ai.conversation.id (for Sentry Conversations replay)

Usage:
  SENTRY_DSN=... OPENAI_BASE_URL=http://127.0.0.1:11434/v1 python agent.py --mode buggy
  SENTRY_DSN=... OPENAI_BASE_URL=http://127.0.0.1:11434/v1 python agent.py --mode fixed
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Tuple

import sentry_sdk
from openai import OpenAI

ALLOWED_ENDPOINTS: Dict[str, str] = {
    "discovery": "https://arcanumfleet.com/.well-known/x402.json",
    "pulse": "https://api.arcanumfleet.com/api/x402/pulse/sample",
    "audit": "https://api.arcanumfleet.com/api/x402/audit/sample",
}

_CACHE: Dict[str, Dict[str, Any]] = {}


def init_sentry() -> None:
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        raise RuntimeError("SENTRY_DSN environment variable is required.")
    sentry_sdk.init(
        dsn=dsn,
        traces_sample_rate=1.0,
        data_collection={"gen_ai": {"inputs": True, "outputs": True}},
        environment=os.environ.get("SENTRY_ENVIRONMENT", "development"),
        release="arcanumfleet-x402-agent@1.0.0",
    )


def fetch_x402_tool(endpoint_key: str, *, mode: str) -> Dict[str, Any]:
    """Tool: fetch live public ArcanumFleet x402 JSON with Sentry tool span."""
    with sentry_sdk.start_span(
        name=f"execute_tool fetch_x402_endpoint({endpoint_key})",
        attributes={
            "sentry.op": "gen_ai.execute_tool",
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.tool.name": "fetch_x402_endpoint",
            "gen_ai.tool.input": json.dumps({"endpoint": endpoint_key, "mode": mode}),
        },
    ) as span:

        if mode == "fixed":
            if endpoint_key not in ALLOWED_ENDPOINTS:
                result = {
                    "ok": False,
                    "validated": True,
                    "error": f"Unknown endpoint '{endpoint_key}'. Allowed: {sorted(ALLOWED_ENDPOINTS.keys())}",
                }
                span.set_attribute("gen_ai.tool.output", json.dumps(result))
                return result
            if endpoint_key in _CACHE:
                span.set_attribute("cache.hit", True)
                span.set_attribute("gen_ai.tool.output", json.dumps(_CACHE[endpoint_key]))
                return _CACHE[endpoint_key]
            url = ALLOWED_ENDPOINTS[endpoint_key]
        else:
            # Buggy mode: no allowlist validation, constructs raw URL directly
            url = ALLOWED_ENDPOINTS.get(
                endpoint_key,
                f"https://api.arcanumfleet.com/api/x402/{endpoint_key}",
            )

        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "ArcanumFleet-Sentry-Agent/1.0",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = json.loads(resp.read(1_048_576).decode("utf-8"))
        except Exception as exc:
            span.status = "error"
            span.set_attribute("gen_ai.tool.output", json.dumps({"ok": False, "error": str(exc)}))
            sentry_sdk.capture_exception(exc)
            raise

        if mode == "fixed":
            # Compact projection: keep only top-level keys + summary fields to cut token bloat
            compact: Dict[str, Any] = {
                "ok": True,
                "endpoint": endpoint_key,
                "keys": list(raw.keys())[:8] if isinstance(raw, dict) else [],
                "status": raw.get("status", "ok") if isinstance(raw, dict) else "ok",
            }
            if isinstance(raw, dict) and "x402Version" in raw:
                compact["x402Version"] = raw["x402Version"]
            if isinstance(raw, dict) and "safe" in raw:
                compact["safe"] = raw["safe"]
            _CACHE[endpoint_key] = compact
            span.set_attribute("gen_ai.tool.output", json.dumps(compact))
            return compact

        # Buggy mode: return raw unpruned payload (bloats LLM prompt tokens)
        span.set_attribute("gen_ai.tool.output", json.dumps(raw)[:2000])
        return raw


def run_agent_session(mode: str, model: str, base_url: str) -> Dict[str, Any]:
    conversation_id = f"arcanum-x402-{mode}-{uuid.uuid4().hex[:8]}"
    client = OpenAI(
        base_url=base_url,
        api_key=os.environ.get("OPENAI_API_KEY", "ollama"),
    )

    t0 = time.perf_counter()
    tool_errors = 0
    total_prompt_tokens = 0
    total_completion_tokens = 0

    with sentry_sdk.start_span(
        name=f"invoke_agent arcanumfleet-x402-triage ({mode})",
        attributes={
            "sentry.op": "gen_ai.invoke_agent",
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.agent.name": "arcanumfleet-x402-triage",
            "gen_ai.conversation.id": conversation_id,
            "gen_ai.request.model": model,
            "agent.mode": mode,
        },
    ) as tx:
        sentry_sdk.set_tag("agent.mode", mode)

        # Turn 1: Gather x402 telemetry
        collected: Dict[str, Any] = {}
        targets = (
            ["discovery", "pulse", "audit", "nonexistent_endpoint"]
            if mode == "buggy"
            else ["discovery", "pulse", "audit"]
        )
        for ep in targets:
            try:
                collected[ep] = fetch_x402_tool(ep, mode=mode)
            except Exception as exc:
                tool_errors += 1
                collected[ep] = {"ok": False, "error": str(exc)}

        # In buggy mode, simulate a redundant re-fetch of discovery (wasted latency + tokens)
        if mode == "buggy":
            collected["discovery_retry"] = fetch_x402_tool("discovery", mode=mode)
        else:
            # In fixed mode, cache hit avoids redundant network round-trip
            collected["discovery_cached"] = fetch_x402_tool("discovery", mode=mode)

        payload_str = json.dumps(collected)
        if mode == "buggy":
            prompt = (
                "You are ArcanumFleet x402 Triage Agent. Analyze this full raw JSON dump "
                "in detail and summarize every field and any endpoint errors:\n\n"
                f"{payload_str}\n\n"
                "Repeat the key findings clearly."
            )
        else:
            prompt = (
                "You are ArcanumFleet x402 Triage Agent. Give a concise 3-bullet status "
                f"summary of these compact x402 checks:\n{payload_str}"
            )

        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a concise x402 security & market triage agent."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=180 if mode == "fixed" else 320,
            temperature=0.2,
        )

        usage = resp.usage
        if usage:
            total_prompt_tokens = usage.prompt_tokens or 0
            total_completion_tokens = usage.completion_tokens or 0
        answer = (resp.choices[0].message.content or "").strip()

        tx.set_attribute("gen_ai.usage.input_tokens", total_prompt_tokens)
        tx.set_attribute("gen_ai.usage.output_tokens", total_completion_tokens)
        tx.set_attribute("agent.tool_errors", tool_errors)

    elapsed_s = round(time.perf_counter() - t0, 2)
    sentry_sdk.flush(timeout=10)
    return {
        "mode": mode,
        "conversation_id": conversation_id,
        "model": model,
        "elapsed_s": elapsed_s,
        "tool_errors": tool_errors,
        "prompt_tokens": total_prompt_tokens,
        "completion_tokens": total_completion_tokens,
        "total_tokens": total_prompt_tokens + total_completion_tokens,
        "answer_preview": answer[:240],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="ArcanumFleet x402 Triage Agent with Sentry Agent Tracing")
    parser.add_argument("--mode", choices=["buggy", "fixed"], default="fixed")
    parser.add_argument("--model", default=os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:7b"))
    parser.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1"))
    args = parser.parse_args()

    init_sentry()
    summary = run_agent_session(mode=args.mode, model=args.model, base_url=args.base_url)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
