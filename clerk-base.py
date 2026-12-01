from langchain_openai import ChatOpenAI
from langchain_openai import OpenAIEmbeddings
from langchain_core.prompts import ChatPromptTemplate
from pathlib import Path

local_llm = ChatOpenAI(
    base_url="http://10.0.0.236:1234/v1",
    api_key="lm-studio",           # Dummy key needed to pass code checks
    model="google/gemma-4-12b-qat",
    temperature=0.05
)

embeddings = OpenAIEmbeddings(
    model= "text-embedding-nomic-embed-text-v1.5",
    api_key="lm-studio",
    base_url= "http://10.0.0.236:1234/v1/",
    check_embedding_ctx_length=False,
)

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyMuPDFLoader

pdf_dir = Path("Ordinances2026")
docs = []

for pdf_path in sorted(pdf_dir.glob("*.pdf")):
    loader = PyMuPDFLoader(str(pdf_path))
    docs.extend(loader.load())
#loader = PyMuPDFLoader("Ordinances2026/2026-01 - 01_13_2026.pdf")
#docs = loader.load()
#print(docs)

text_splitter = RecursiveCharacterTextSplitter(chunk_size=2000, chunk_overlap=250)
splits = text_splitter.split_documents(docs)

from langchain_chroma import Chroma

db = Chroma.from_documents(
    documents=splits,
    embedding=embeddings,
    persist_directory="./local_chroma_db" # Saved to this folder
)

retriever = db.as_retriever(search_kwargs={"k": 3})


prompt = ChatPromptTemplate.from_messages([
    ('system','You are a knowledgeable legal assistant who answers questions concisely with evidence from documents.'),
    ('user','Question: {question}\nContext: {context}')
])

chain = prompt | local_llm

query = "When was ordinance 15 voted on?"


retrieved_docs = retriever.invoke(query)
docs_content = "\n\n".join(doc.page_content for doc in retrieved_docs)


response = chain.invoke({
    'question':query,
    'context':docs_content
})

print(response.content)