"""Keep runtime retrieval and ingestion on the same embedding profile."""

import hashlib
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from langchain_pinecone import PineconeVectorStore

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def embedding_profile():
    provider = os.getenv("Embeddings_model", "LOCAL").strip().upper()
    if provider == "OPENAI":
        return "fde-sop-index-openai", "text-embedding-3-small", 1536, "sop-v1"
    if provider == "LOCAL":
        model = os.getenv("Local_Embedding_Model", "BAAI/bge-m3").strip()
        model_id = hashlib.sha256(model.encode()).hexdigest()[:12]
        return "fde-sop-index-local", model, 1024, f"sop-v1-{model_id}"
    raise ValueError("Embeddings_model must be LOCAL or OPENAI.")


@lru_cache(maxsize=1)
def embedding_client():
    index_name, model, _, _ = embedding_profile()
    if index_name == "fde-sop-index-openai":
        from langchain_openai import OpenAIEmbeddings

        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise ValueError("OPENAI_API_KEY is required for OpenAI embeddings.")
        return OpenAIEmbeddings(model=model, api_key=key)

    from langchain_huggingface import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(model_name=model, model_kwargs={"device": "cpu"})


@lru_cache(maxsize=1)
def get_sop_retriever():
    index_name, _, _, namespace = embedding_profile()
    store = PineconeVectorStore(
        index_name=index_name, embedding=embedding_client(), namespace=namespace,
    )
    return store.as_retriever(search_kwargs={"k": 2})
