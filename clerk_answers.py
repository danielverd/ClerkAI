from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate

from pydantic import BaseModel
import networkx as nx
from collections import deque


local_llm = ChatOpenAI(
    base_url="http://127.0.0.1:1234/v1",
    api_key="lm-studio",           # Dummy key needed to pass code checks
    model="google/gemma-4-12b-qat",
    temperature=0.0
)


entry_prompt = ChatPromptTemplate.from_template("""
Given this question, identify which entity from the list below is the best starting point for examination. Do not make inferences at this point, 
just determine what what the main topic of the query is.
Return ONLY the exact entity name from the list, nothing else.

Question: {question}
Entities: {entities}
""")
def resolve_entry_node(question, graph):
    entities = list(graph.nodes)
    response = local_llm.invoke(
        entry_prompt.format(question=question, entities=entities)
    ).content.strip()
    return response


def candidate_edges(graph: nx.Graph, node: str, evidence) -> list:
    """Deterministic pre-filtering: do this in Python so the LLM sees fewer, better options."""
    edges = [(s, r, t) for s, t, r in graph.out_edges(node, data="relation")]
    return [e for e in edges if e not in evidence]


answer_prompt = ChatPromptTemplate.from_template("""
You are navigating a knowledge graph of city ordinances to answer a question.
Question: {question}
Path so far: {candidate_edgelist}

Does the information contained in the edgelist answer the question?

Respond with ONLY a True/False value in verdict.
""")
class EdgeJudgment2(BaseModel):
    verdict: bool
judge_llm = local_llm.with_structured_output(EdgeJudgment2)
def is_answered(question,candidate_edgelist):
    response = judge_llm.invoke(
        answer_prompt.format(question=question, candidate_edgelist=candidate_edgelist)
        )
    r1 = response.verdict
    
    return r1


edge_prompt = ChatPromptTemplate.from_template("""
You are navigating a knowledge graph of city ordinances to answer a question.
Question: {question}
Collected edges so far: {path}
You are evaluating which of the edges from the currently collected edges are potentially relevant to finding the answer. The edge list is as follows: {edgelist}

Which of the following edges are worth following to answer the question?

Each ordinance has these pieces of information available
class OrdinanceFacts(BaseModel):
    '''Information about a City of Coral Gables Ordinance to be used for building a knowledge graph.'''
    ordinance_number:str
    ordinance_name:str
    approval_date:date
    moved_by:str
    seconded_by:str
    yeas:list[str]
    nays:list[str]
    file_name:str
    summary:str

Respond by listing only the edges that are worth following. Return an answer in 1500 tokens or less.
""")
class EdgeJudgment(BaseModel):
    edgelist:list[tuple]
judgement_llm = local_llm.with_structured_output(EdgeJudgment)
def judge_edge_relevance(question, path, edgelist):
    response = judgement_llm.invoke(
            edge_prompt.format(question=question, path=path, edgelist=edgelist)
        )
    return response.edgelist


synthesis_prompt = ChatPromptTemplate.from_template("""
Answer the following question succinctly, using only information from the nodes and edges retrieved.
If you do not have enough evidence to answer the question completely, say so and do not speculate.
Question: {question}
Evidence collected: {path}
""")
def synthesize_answer(question, candidate_path):
    #response = local_llm.invoke(
        #synthesis_prompt.format(question=question, path=candidate_path)
    #).content.strip()
    response = synthesis_prompt.format(question=question, path=candidate_path)
    for chunk in local_llm.stream(response):
        if chunk.content:
           yield chunk.content


rewrite_prompt = ChatPromptTemplate.from_template("""
Rewrite the user's latest question as a standalone question, using the recent conversation
and the list of entities the previous answer was about.
 
Rules:
- Replace references such as "it", "that", "them", "he" with the exact entity names from the
  list when they clearly refer to those entities.
- If the question is already complete on its own, return it unchanged.
- Do not answer the question, and do not add information the user did not ask for.
- Return ONLY the rewritten question.
 
Recent conversation:
{conversation}
 
Entities from the previous answer: {entities}
 
Latest question: {question}
""")
def rewrite_question(question, history, focus_nodes, max_messages=6, max_chars=300):
    lines = [f"{m['role']}: {m['content'][:max_chars]}" for m in history[-max_messages:]]
    lines = "\n".join(lines)

    response = local_llm.invoke(
        rewrite_prompt.format(
            conversation=lines,
            entities=focus_nodes or "none",
            question=question,
        )
    ).content.strip().strip('"')
    return response or question


def build_focus(entry_node, evidence, max_items=10):
    """What this answer was about, in the shape the frontend round-trips (FocusDoc)."""
    nodes = [entry_node]
    for _src, _rel, tgt in evidence:
        # Temporary heuristic: skip long labels (summaries, official names).
        # Once nodes have a "kind" tag, filter on kind instead.
        if tgt not in nodes and len(str(tgt)) <= 60:
            nodes.append(tgt)
    return [{"doc": n, "graphs": []} for n in nodes[:max_items]]


def clean_focus(focus, graph):
    """Focus arrives from the browser, so keep only names that are real nodes in the graph."""
    return [f["doc"] for f in focus if isinstance(f, dict) and f.get("doc") in graph]


def graph_rag_with_backtracking(question, graph, history, focus, max_depth=4):
    focus_nodes = clean_focus(focus,graph)

    if history:
        yield {"kind": "status", "text": "Interpreting the question in context…"}
        question = rewrite_question(question, history, focus_nodes)
        yield {"kind": "status", "text": f"Interpreting as: {question}"}

    yield {"kind": "status", "text": "Finding the starting point…"}
    entry_node = resolve_entry_node(question,graph)
    yield {"kind": "status", "text": f"Starting with {str(entry_node)[:60]}…"}

    evidence = []
    visited = [entry_node]
    seen = deque([(entry_node,0)])

    while seen:
        node, depth = seen.popleft()
        if depth >= max_depth:
            continue

        yield {"kind": "status", "text": f"Reading connections for {str(node)[:60]}…"}
        candidates = candidate_edges(graph,node,visited)
        if not candidates:
            continue

        chosen = judge_edge_relevance(question, evidence, candidates)
        #expansions += 1

        for edge in chosen:
            evidence.append(edge)
            target = edge[2]
            if target not in visited:
                visited.append(target)
                seen.append((target,depth+1))

        if chosen and is_answered(question,evidence):
            break
    yield {"kind": "status", "text": "Formulating response from gathered evidence…"}

    for chunk in synthesize_answer(question,evidence):
        yield {"kind": "token", "text": chunk}
    yield {"kind": "result", "entry_node": entry_node, "evidence": evidence}

    # WRITE focus: remember what this answer was about, for the next turn.
    yield {
        "kind": "result",
        "entry_node": entry_node,
        "evidence": evidence,
        "focus": build_focus(entry_node, evidence),
    }



if __name__ == "__main__":
    G = nx.read_graphml("ordinance_graph.graphml")

    # Simulate turn 2 of a conversation, exactly as the frontend would send it.
    history = [
        {"role": "user", "content": "Who seconded Ordinance 2026-01?"},
        {"role": "assistant", "content": "Anderson seconded ORD2026-01."},
    ]
    focus = [{"doc": "ORD2026-01", "graphs": []}]
 
    for event in graph_rag_with_backtracking("Who moved it?", G, history, focus):
        print(event)
