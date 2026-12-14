from langchain_openai import ChatOpenAI
from langchain_openai import OpenAIEmbeddings
from langchain_core.prompts import ChatPromptTemplate
from pathlib import Path
from pydantic import BaseModel
from datetime import date
import networkx as nx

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

local_llm = ChatOpenAI(
    base_url="http://127.0.0.1:1234/v1",
    api_key="lm-studio",           # Dummy key needed to pass code checks
    model="google/gemma-4-12b-qat",
    temperature=0.0
)
structured_model = local_llm.with_structured_output(OrdinanceFacts,include_raw=True)

embeddings = OpenAIEmbeddings(
    model= 'google/gemma-4-12b-qat',#"text-embedding-nomic-embed-text-v1.5",
    api_key="lm-studio",
    base_url= "http://127.0.0.1:1234/v1/",
    check_embedding_ctx_length=False,
)

GRAPH_PATH = 'ordinance_graph.graphml'
PROCESSED_LOG = Path("processed_files.txt")
processed = set(PROCESSED_LOG.read_text().splitlines()) if PROCESSED_LOG.exists() else set()

from langchain_community.document_loaders import PyMuPDFLoader

pdf_dir = Path("Ordinances2026")
docs = []

try:
    G = nx.read_graphml(GRAPH_PATH, force_multigraph=True)
except FileNotFoundError:
    G = nx.MultiDiGraph()

for pdf_path in sorted(pdf_dir.glob("*.pdf")): #[:3]
    if pdf_path.name in processed:
        continue
    loader = PyMuPDFLoader(str(pdf_path))
    #print(loader.load())

    prompt = ChatPromptTemplate.from_template("""
        Ordinance text: {doc}

        Based on the ordinance text, what is the official name of the Ordinance? What date was it approved? Who started the motion (moved the document)? Who seconded it?
        Who voted yea and who voted nay? What is the filename?
        Let ordinance_number be equal to the string literal "ORD" + the identified number from the document.
        Finally, provide a summary of the ordinance that mentions every relevant entity.

        Respond by filling out a Python dict. The summary does not need to contain voting information, since we store that elsewhere. 
        Double check the approval date by comparing it to the file name so that invalid date object isn't inserted.
        """)

    chain = prompt | structured_model

    response = chain.invoke({
        'doc':loader.load()
        })

    print(response['parsed'],type(response['parsed']))

    
    G.add_edge(response['parsed'].ordinance_number, response['parsed'].ordinance_name, relation="officially_named")
    G.add_edge(response['parsed'].ordinance_number, response['parsed'].moved_by, relation="moved_by")
    G.add_edge(response['parsed'].ordinance_number, response['parsed'].seconded_by, relation="seconded_by")
    G.add_edge(response['parsed'].ordinance_number, str(response['parsed'].approval_date), relation="approved_on")
    G.add_edge(response['parsed'].ordinance_number, response['parsed'].file_name, relation="file_located_at")
    G.add_edge(response['parsed'].ordinance_number, response['parsed'].summary, relation="summarized_as")

    for c in response['parsed'].yeas:
        G.add_edge(c, response['parsed'].ordinance_number, relation="voted_yea")
        G.add_edge(response['parsed'].ordinance_number, c, relation="voted_yea_by")
    for c in response['parsed'].nays:
        G.add_edge(c, response['parsed'].ordinance_number, relation="voted_nay")
        G.add_edge(response['parsed'].ordinance_number, c, relation="voted_nay_by")

    print(G.edges)
    nx.write_graphml(G, "ordinance_graph.graphml")
    processed.add(pdf_path.name)
    with open(PROCESSED_LOG, "a") as f:
        f.write(pdf_path.name + "\n")

    #exit()