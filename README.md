# BootX Agent 🔍

> Ask plain-English questions about your operational data. BootX autonomously writes Splunk queries, runs them live, interprets the results, and answers — no SPL knowledge required.

Built for the **Splunk Agentic Ops Hackathon** · Platform & Developer Experience track.

---

## What it does

BootX is an AI agent that bridges the gap between operational questions and Splunk data. You type a question like _"Why did error rates spike at 3am?"_ and the agent:

1. Explores available indexes to understand your data landscape
2. Writes and executes SPL queries autonomously
3. Iterates — adjusting queries based on what it finds
4. Returns a clear, plain-English answer with key findings

Every tool call is shown in real-time in the Agent Trace panel so you can see exactly how it reached its answer.

---

## Architecture

```
┌─────────────────────────────────────────────────┐
│                  Browser UI                      │
│  ┌─────────────────────┐  ┌──────────────────┐  │
│  │   Chat Interface    │  │   Agent Trace    │  │
│  │  (question/answer)  │  │  (live tool log) │  │
│  └──────────┬──────────┘  └──────────────────┘  │
└─────────────┼───────────────────────────────────┘
              │ HTTP POST /api/ask
┌─────────────▼───────────────────────────────────┐
│              FastAPI Backend                     │
│                                                  │
│   ┌─────────────────────────────────────────┐   │
│   │           Agent Loop (Python)           │   │
│   │                                         │   │
│   │  User question                          │   │
│   │       ↓                                 │   │
│   │  Claude (claude-sonnet-4) ◄─────────┐  │   │
│   │       ↓ tool_use                    │  │   │
│   │  Tool Executor                      │  │   │
│   │  ├─ run_spl_query()         results ┘  │   │
│   │  ├─ get_splunk_indexes()               │   │
│   │  ├─ get_field_summary()               │   │
│   │  └─ get_sample_events()               │   │
│   │       ↓                                 │   │
│   │  Final answer (end_turn)               │   │
│   └─────────────────────────────────────────┘   │
└──────────────────────┬──────────────────────────┘
                       │ splunk-sdk (port 8089)
┌──────────────────────▼──────────────────────────┐
│              Splunk Enterprise                   │
│         (local or remote instance)               │
│   Indexes · Search API · REST Management         │
└─────────────────────────────────────────────────┘
                       │
              Anthropic Claude API
              (claude-sonnet-4-20250514)
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| AI Agent | Anthropic Claude (claude-sonnet-4) |
| Backend | Python 3.11+, FastAPI |
| Splunk SDK | splunk-sdk (Python) |
| Frontend | Vanilla HTML/CSS/JS (zero dependencies) |
| Transport | REST / JSON |

---

## Quickstart

### 1. Prerequisites
- Python 3.11+
- Splunk Enterprise (free trial or Developer License)
- Anthropic API key

### 2. Clone & install

```bash
git clone https://github.com/YOUR_USERNAME/bootx.git
cd bootx/backend
pip install -r requirements.txt
```

### 3. Configure environment

```bash
cp .env.example .env
# Edit .env with your values:
#   ANTHROPIC_API_KEY=sk-ant-...
#   SPLUNK_HOST=localhost
#   SPLUNK_PORT=8089
#   SPLUNK_USERNAME=admin
#   SPLUNK_PASSWORD=your_password
```

### 4. Run

```bash
cd backend
uvicorn main:app --reload --port 8000
```

Open [http://localhost:8000](http://localhost:8000)

---

## Agent Tools

| Tool | Description |
|---|---|
| `run_spl_query` | Execute any SPL query, return up to N rows |
| `get_splunk_indexes` | List all available indexes |
| `get_field_summary` | Get top fields in an index (for data discovery) |
| `get_sample_events` | Fetch raw sample events to understand data shape |

The agent decides which tools to call and in what order. It iterates up to 6 tool calls per question before returning an answer.

---

## Example Questions

- _"Why did error rates spike in the last 24 hours?"_
- _"Which hosts have the highest CPU utilization today?"_
- _"Show me the top 10 slowest API endpoints this week"_
- _"Are there any failed login attempts in the last hour?"_
- _"What's the event volume trend for the past 7 days?"_

---

## License

MIT — see [LICENSE](LICENSE)
