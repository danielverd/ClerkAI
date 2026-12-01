"""FastAPI layer between the SvelteKit frontend and the graph traversal.

Contract (from frontend/src/lib/api.ts): POST /chat/stream with {message, history, focus}.
The response is NDJSON, one JSON event per line:
  {"type": "token", "text": "..."}                         append text to the answer
  {"type": "table", "csv": "..."}                          show a table instead of text
  {"type": "done", "debug": {...} | null, "output_mode": "text" | "table"}   always last

Your pipeline plugs in as run_query(question, graph, history), a generator yielding dicts:
  {"kind": "status", "text": "..."}                        optional progress note (goes to the debug panel)
  {"kind": "token",  "text": "..."}                        a piece of the final answer
  {"kind": "result", "entry_node": str, "evidence": [(src, rel, tgt), ...]}   once, at the end

Run:  uvicorn api:app --reload --port 8000
"""
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import networkx as nx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

log = logging.getLogger("clerk-api")
logging.basicConfig(level=logging.INFO)

GRAPH_PATH = "ordinance_graph.graphml"

try:
    from clerk_answers import graph_rag_with_backtracking  # your real implementation
    pipeline = graph_rag_with_backtracking
    #pipeline = None
except ImportError:
    pipeline = None


def fake_run_query(question, graph, history, focus):
    """Stand-in so you can test the frontend wiring before the real pipeline is connected."""
    yield {"kind": "status", "text": "fake pipeline: graph_rag_pipeline.run_query not found"}

    yield {"kind": "status", "text": "Finding the starting point…"}
    time.sleep(2)
    yield {"kind": "status", "text": "Reading connections…"}
    time.sleep(2)

    for word in f"(fake streamed answer to: {question})".split():
        time.sleep(0.05)
        yield {"kind": "token", "text": word + " "}
    yield {"kind": "result", "entry_node": None, "evidence": []}


if pipeline is None:
    log.warning("graph_rag_pipeline.run_query not found; using the fake pipeline")
    pipeline = fake_run_query


@asynccontextmanager
async def lifespan(app: FastAPI):
    if Path(GRAPH_PATH).exists():
        app.state.graph = nx.read_graphml(GRAPH_PATH)
        log.info("Loaded graph: %d nodes, %d edges",
                 app.state.graph.number_of_nodes(), app.state.graph.number_of_edges())
    else:
        log.warning("%s not found; starting with an empty graph", GRAPH_PATH)
        app.state.graph = nx.MultiDiGraph()
    yield


app = FastAPI(lifespan=lifespan)

# The SvelteKit dev server (5173) and preview server (4173) call this API cross-origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:4173", "http://127.0.0.1:4173",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[Message] = []
    focus: list[dict] = []  # round-tripped by the frontend; unused for now


def to_line(obj: dict) -> str:   
    return json.dumps(obj) + "\n"


@app.get("/health")
def health():
    g = app.state.graph
    return {"nodes": g.number_of_nodes(), "edges": g.number_of_edges()}


@app.post("/chat/stream")
def chat_stream(req: ChatRequest):
    # A plain (sync) generator: Starlette runs it in a threadpool, so the blocking
    # LLM calls inside the pipeline don't freeze the server's event loop.
    def events():
        debug: dict = {"trace": []}
        try:
            for item in pipeline(req.message, app.state.graph, [m.model_dump() for m in req.history], req.focus):
                kind = item["kind"]
                if kind == "token":
                    yield to_line({"type": "token", "text": item["text"]})
                elif kind == "status":
                    debug["trace"].append(item["text"])
                    yield to_line({"type": "status", "text": item["text"]})
                elif kind == "result":
                    debug["entry_node"] = item["entry_node"]
                    debug["path"] = [list(e) for e in item["evidence"]]
                    debug["focus"] = item.get("focus", [])
                elif kind == "status":
                    debug["trace"].append(item["text"])
                    yield to_line({"type": "status", "text": item["text"]})
        except Exception as e:
            log.exception("pipeline failed")
            yield to_line({"type": "token", "text": f"\n\nSomething went wrong: {e}"})
        # The frontend reads debug.focus if present; omitting it keeps its current focus.
        yield to_line({"type": "done", "debug": debug, "output_mode": "text"})

    return StreamingResponse(events(), media_type="application/x-ndjson")
