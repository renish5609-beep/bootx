"""
BootX Agent — Backend
FastAPI server that runs a Claude-powered agentic loop over Splunk.
"""

import os
import json
import time
import splunklib.client as splunk_client
import splunklib.results as splunk_results
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Any
import anthropic

app = FastAPI(title="BootX Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Splunk connection (reads from env) ────────────────────────────────────────
def get_splunk_service():
    return splunk_client.connect(
        host=os.getenv("SPLUNK_HOST", "localhost"),
        port=int(os.getenv("SPLUNK_PORT", "8089")),
        username=os.getenv("SPLUNK_USERNAME", "admin"),
        password=os.getenv("SPLUNK_PASSWORD", "changeme"),
    )

# ── Tool implementations ──────────────────────────────────────────────────────
def run_spl_query(spl: str, max_results: int = 50, earliest: str = "-24h", latest: str = "now") -> dict:
    """Execute a SPL query against Splunk and return results."""
    try:
        service = get_splunk_service()
        job = service.jobs.create(
            spl,
            earliest_time=earliest,
            latest_time=latest,
            exec_mode="blocking",
        )
        reader = splunk_results.JSONResultsReader(job.results(output_mode="json", count=max_results))
        rows = []
        for result in reader:
            if isinstance(result, dict):
                rows.append(result)
        job.cancel()
        return {"success": True, "count": len(rows), "results": rows}
    except Exception as e:
        return {"success": False, "error": str(e), "results": []}


def get_splunk_indexes() -> dict:
    """Return a list of available Splunk indexes."""
    try:
        service = get_splunk_service()
        indexes = [idx.name for idx in service.indexes]
        return {"success": True, "indexes": indexes}
    except Exception as e:
        return {"success": False, "error": str(e), "indexes": []}


def get_field_summary(index: str, earliest: str = "-24h") -> dict:
    """Return the top fields available in a given index over the time window."""
    spl = f"| fieldsummary index={index} | head 30 | fields field, count, distinct_count"
    return run_spl_query(spl, max_results=30, earliest=earliest)


def get_sample_events(index: str, source: str = None, count: int = 5) -> dict:
    """Fetch a few raw sample events to understand data shape."""
    source_filter = f'source="{source}"' if source else ""
    spl = f'search index={index} {source_filter} | head {count} | table _time, _raw'
    return run_spl_query(spl, max_results=count)


# ── Tool registry for Claude ──────────────────────────────────────────────────
TOOLS = [
    {
        "name": "run_spl_query",
        "description": (
            "Execute a Splunk SPL query and return results. "
            "Use this to answer questions about operational data. "
            "Always limit results with `| head N` or `| stats` aggregations to avoid huge payloads. "
            "Returns up to max_results rows."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "spl": {"type": "string", "description": "The full SPL query string"},
                "max_results": {"type": "integer", "description": "Max rows to return (default 50)", "default": 50},
                "earliest": {"type": "string", "description": "Earliest time modifier, e.g. -24h, -7d", "default": "-24h"},
                "latest": {"type": "string", "description": "Latest time modifier", "default": "now"},
            },
            "required": ["spl"],
        },
    },
    {
        "name": "get_splunk_indexes",
        "description": "List all available Splunk indexes. Call this first if you're unsure which index to search.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_field_summary",
        "description": "Get the top fields available in a Splunk index. Useful for understanding data shape before writing queries.",
        "input_schema": {
            "type": "object",
            "properties": {
                "index": {"type": "string", "description": "The Splunk index name"},
                "earliest": {"type": "string", "description": "Time window to sample", "default": "-24h"},
            },
            "required": ["index"],
        },
    },
    {
        "name": "get_sample_events",
        "description": "Fetch a few raw sample events from an index to understand the data format.",
        "input_schema": {
            "type": "object",
            "properties": {
                "index": {"type": "string", "description": "The Splunk index name"},
                "source": {"type": "string", "description": "Optional source filter"},
                "count": {"type": "integer", "description": "Number of events to sample", "default": 5},
            },
            "required": ["index"],
        },
    },
]

TOOL_FN_MAP = {
    "run_spl_query": run_spl_query,
    "get_splunk_indexes": get_splunk_indexes,
    "get_field_summary": get_field_summary,
    "get_sample_events": get_sample_events,
}

SYSTEM_PROMPT = """You are BootX, an expert Splunk query agent. Your job is to answer operational questions by autonomously writing and running SPL queries against a live Splunk instance.

Guidelines:
- Always explore available indexes if you're unsure where data lives
- Write clean, efficient SPL — use stats, timechart, and table commands to summarize
- Limit raw results to avoid large payloads (use | head 50 or aggregations)
- If a query returns no results, try adjusting the time range or index
- After getting results, interpret them clearly for the user — don't just dump raw data
- If multiple queries are needed to fully answer a question, run them all before responding
- Max 6 tool calls per question to keep responses snappy
- When you have a confident answer, respond in clear plain English with key findings highlighted
"""

# ── Agent loop ────────────────────────────────────────────────────────────────
def run_agent(question: str, max_iterations: int = 6) -> dict:
    claude = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    messages = [{"role": "user", "content": question}]
    agent_steps = []
    iteration = 0

    while iteration < max_iterations:
        iteration += 1
        response = claude.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        # Collect text and tool use blocks
        tool_uses = []
        text_blocks = []
        for block in response.content:
            if block.type == "tool_use":
                tool_uses.append(block)
            elif block.type == "text":
                text_blocks.append(block.text)

        # Append assistant turn
        messages.append({"role": "assistant", "content": response.content})

        # If no tool calls → Claude is done
        if response.stop_reason == "end_turn" or not tool_uses:
            return {
                "answer": "\n".join(text_blocks),
                "steps": agent_steps,
                "iterations": iteration,
            }

        # Execute all tool calls
        tool_results = []
        for tool_use in tool_uses:
            fn = TOOL_FN_MAP.get(tool_use.name)
            if fn:
                result = fn(**tool_use.input)
            else:
                result = {"error": f"Unknown tool: {tool_use.name}"}

            step = {
                "tool": tool_use.name,
                "input": tool_use.input,
                "output_preview": str(result)[:300],
            }
            agent_steps.append(step)

            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tool_use.id,
                "content": json.dumps(result),
            })

        messages.append({"role": "user", "content": tool_results})

    return {
        "answer": "I reached the maximum number of steps. Here's what I found so far.",
        "steps": agent_steps,
        "iterations": iteration,
    }


# ── API routes ────────────────────────────────────────────────────────────────
class QuestionRequest(BaseModel):
    question: str

@app.post("/api/ask")
async def ask(req: QuestionRequest):
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    result = run_agent(req.question)
    return result

@app.get("/api/health")
async def health():
    try:
        indexes = get_splunk_indexes()
        return {"status": "ok", "splunk": indexes}
    except Exception as e:
        return {"status": "degraded", "error": str(e)}

# Serve frontend
app.mount("/", StaticFiles(directory="../frontend", html=True), name="frontend")
