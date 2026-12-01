# ClerkAI

A chat assistant that answers questions about City of Coral Gables ordinances.

Ordinance PDFs are turned into a knowledge graph (who moved, seconded and voted on each
ordinance, when it was approved, and a summary). Questions are answered by walking that
graph with a local LLM and streaming the answer to a web chat interface.

```
Ordinances2026/*.pdf ──read-docs.py──▶ ordinance_graph.graphml
                                              │
           frontend (SvelteKit) ◀──NDJSON── api.py ──▶ clerk_answers.py ──▶ LM Studio
```

## Project layout

| Path | What it is |
|---|---|
| `read-docs.py` | Ingestion: extracts facts from each PDF with the LLM and writes `ordinance_graph.graphml` |
| `clerk_answers.py` | Question answering: picks a starting node, explores the graph, streams an answer |
| `api.py` | FastAPI server the frontend talks to (`POST /chat/stream`, `GET /health`) |
| `frontend/` | SvelteKit + Tailwind chat UI |
| `processed_files.txt` | PDFs already ingested, so `read-docs.py` skips them |
| `clerk-base.py` | Earlier vector-search (Chroma) prototype; not used by the app |

## Prerequisites

- **Python 3.11+** (developed with conda)
- **Node.js 20+** and npm
- **[LM Studio](https://lmstudio.ai/)** running its local server on port `1234` with the
  model `google/gemma-4-12b-qat` loaded

All Python scripts talk to LM Studio at `http://127.0.0.1:1234/v1`. If LM Studio runs on
Windows and the code runs in WSL, make sure that address reaches it, or change `base_url`
in `clerk_answers.py` and `read-docs.py`.

## Setup

### Python backend

The project uses a conda environment called `clerkai`:

```bash
conda activate clerkai
pip install -r requirements.txt
```

### Frontend

```bash
cd frontend
npm install
```

The frontend calls the API at `http://localhost:8000` by default. To point it elsewhere,
set `VITE_API_URL` in `frontend/.env`:

```
VITE_API_URL=http://localhost:8000
```

## Running

### 1. Build the knowledge graph

Put ordinance PDFs in `Ordinances2026/`, start LM Studio, then from the project root:

```bash
python read-docs.py
```

Files listed in `processed_files.txt` are skipped. To rebuild from scratch, delete
`processed_files.txt` and `ordinance_graph.graphml` first.

> **Known issue:** `read-docs.py` starts from an empty graph on each run and overwrites
> `ordinance_graph.graphml`, so ordinances from earlier runs are lost. Until that's fixed,
> rebuild from scratch rather than ingesting in batches.

### 2. Start the API

From the project root (it loads `ordinance_graph.graphml` from the current directory):

```bash
uvicorn api:app --reload --port 8000
```

Check it's up: <http://localhost:8000/health> shows the graph's node and edge counts.
If `clerk_answers.py` can't be imported, the API falls back to a fake pipeline so you can
still test the frontend.

### 3. Start the frontend

In a second terminal:

```bash
cd frontend
npm run dev
```

Open <http://localhost:5173>. Tick **Debug** in the header to see the graph path and
trace behind each answer.

### Trying the pipeline without the UI

```bash
python clerk_answers.py
```

Runs a sample two-turn conversation against the graph and prints each event.

## API contract

`POST /chat/stream` with:

```json
{ "message": "Who seconded Ordinance 2026-04?", "history": [], "focus": [] }
```

The response is newline-delimited JSON, one event per line:

| Event | Meaning |
|---|---|
| `{"type": "status", "text": ...}` | Progress note shown while the answer is being built |
| `{"type": "token", "text": ...}` | Next piece of the answer |
| `{"type": "table", "csv": ...}` | Show a table instead of text |
| `{"type": "done", "debug": {...}, "output_mode": "text"}` | Always last; `debug.focus` is sent back on the next request so follow-up questions keep context |
