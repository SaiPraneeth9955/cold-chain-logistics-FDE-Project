"""Synchronize an approved policy corpus to a pre-provisioned Pinecone index."""

import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd
import pypdf
from langchain_core.documents import Document
from langchain_pinecone import PineconeVectorStore
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from pinecone import Pinecone

from src.database import PROJECT_ROOT
from src.sop_store import embedding_client, embedding_profile

SUPPORTED_FORMATS = {".md", ".txt", ".pdf", ".csv", ".xlsx"}
BATCH_SIZE = 100
CACHE_DIR = PROJECT_ROOT / "data/cache"


def parse_and_chunk_document(path: Path) -> list[Document]:
    ext = path.suffix.lower()
    splitter = RecursiveCharacterTextSplitter(chunk_size=600, chunk_overlap=60)
    if ext == ".md":
        headers = [("#" * depth, f"Header_{depth}") for depth in range(1, 4)]
        documents = MarkdownHeaderTextSplitter(headers).split_text(path.read_text(encoding="utf-8"))
    elif ext == ".txt":
        documents = [Document(page_content=path.read_text(encoding="utf-8"))]
    elif ext == ".pdf":
        with path.open("rb") as file:
            reader = pypdf.PdfReader(file)
            documents = [
                Document(page_content=content, metadata={"page_number": number})
                for number, page in enumerate(reader.pages, start=1)
                if (content := page.extract_text()) and content.strip()
            ]
    elif ext in {".csv", ".xlsx"}:
        frame = pd.read_csv(path) if ext == ".csv" else pd.read_excel(path)
        documents = []
        for index, row in frame.iterrows():
            content = " | ".join(
                f"{column}: {value}" for column, value in row.items()
                if pd.notna(value) and str(value).strip()
            )
            if content:
                documents.append(Document(page_content=content, metadata={"row_index": int(index)}))
        return documents
    else:
        raise ValueError("Unsupported SOP document format.")
    return [chunk for chunk in splitter.split_documents(documents) if chunk.page_content.strip()]


def load_cache(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save_cache(path, cache):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as handle:
        json.dump(cache, handle, indent=2, sort_keys=True)
        temp = Path(handle.name)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def sync_files(files, cache, index, store, namespace):
    updated = dict(cache)
    for filename, path in files.items():
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        prefix = hashlib.sha256(filename.encode()).hexdigest() + "#"
        remote_ids = {item for page in index.list(prefix=prefix, namespace=namespace) for item in page}
        cached = cache.get(filename, {})
        if cached.get("digest") == digest and remote_ids == set(cached["ids"]):
            print(f"Unchanged: {filename}")
            continue
        chunks = parse_and_chunk_document(path)
        if not chunks:
            raise ValueError(f"No indexable text: {filename}")
        ids = [f"{prefix}{number}" for number in range(len(chunks))]
        for chunk in chunks:
            chunk.metadata.update(
                source_file=filename, file_format=path.suffix[1:].upper(), document_type="Compliance Asset",
            )
        for offset in range(0, len(chunks), BATCH_SIZE):
            end = offset + BATCH_SIZE
            store.add_documents(chunks[offset:end], ids=ids[offset:end], async_req=False)
        stale_ids = sorted(remote_ids.difference(ids))
        for offset in range(0, len(stale_ids), BATCH_SIZE):
            index.delete(ids=stale_ids[offset:offset + BATCH_SIZE], namespace=namespace)
        updated[filename] = {"digest": digest, "ids": ids}
        print(f"Indexed {len(chunks)} chunk(s): {filename}")

    for filename in sorted(cache.keys() - files.keys()):
        ids = cache[filename]["ids"]
        for offset in range(0, len(ids), BATCH_SIZE):
            index.delete(ids=ids[offset:offset + BATCH_SIZE], namespace=namespace)
        del updated[filename]
        print(f"Removed cached chunks: {filename}")
    return updated


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--policy", type=Path, default=PROJECT_ROOT / "data/policy/demo_sop.md",
        help="Authorized file or directory; defaults to the fictional policy only.",
    )
    path = cli.parse_args().policy
    if path.is_dir():
        candidates = sorted(path.iterdir())
    else:
        candidates = [path]
    files = {p.name: p for p in candidates if p.is_file() and p.suffix.lower() in SUPPORTED_FORMATS}
    if not files:
        cli.error("No supported policy documents found. No vector changes were made.")

    index_name, model_name, dimension, namespace = embedding_profile()
    if not os.getenv("PINECONE_API_KEY"):
        cli.error("Set PINECONE_API_KEY before ingestion.")
    pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
    description = pc.describe_index(index_name)
    if description.dimension != dimension or description.metric != "cosine":
        cli.error(f"{index_name} must use {dimension} dimensions and cosine similarity.")
    if not description.status["ready"]:
        cli.error(f"{index_name} is not ready.")
    index = pc.Index(host=description.host)
    store = PineconeVectorStore(index=index, embedding=embedding_client(), namespace=namespace)
    cache_key = hashlib.sha256(
        f"{index_name}:{description.host}:{model_name}:{namespace}".encode()
    ).hexdigest()[:20]
    cache_path = CACHE_DIR / f"sop-{cache_key}.json"
    save_cache(cache_path, sync_files(files, load_cache(cache_path), index, store, namespace))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        logging.error("SOP ingestion failed (%s). Check index configuration, input and credentials.", type(error).__name__)
        raise SystemExit(1) from None
