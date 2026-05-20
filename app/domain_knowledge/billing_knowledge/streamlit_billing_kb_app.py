"""Streamlit UI for Billing KB retrieval + Azure LLM answers.

Run:
    uv run streamlit run app/domain_knowledge/billing_knowledge/streamlit_billing_kb_app.py
"""

from __future__ import annotations

import asyncio
import os
from typing import Sequence

import streamlit as st
from dotenv import load_dotenv
from litellm import acompletion

from app.domain_knowledge.billing_knowledge.ask_billing_kb import (
    BILLING_COLLECTION,
    BILLING_DATASET,
    BillingSearchHit,
    format_excerpt,
    search_billing_kb,
)


load_dotenv(override=True)


def _resolve_azure_llm_model() -> tuple[str, str]:
    deployment = (os.getenv("LLM_AZURE_DEPLOYMENT") or "").strip()
    api_version = (os.getenv("LLM_AZURE_API_VERSION") or "").strip()
    if not deployment:
        raise EnvironmentError("Missing LLM_AZURE_DEPLOYMENT in environment.")
    if not api_version:
        raise EnvironmentError("Missing LLM_AZURE_API_VERSION in environment.")
    return f"azure/{deployment}", api_version


def _resolve_azure_base_and_key() -> tuple[str, str]:
    api_base = (os.getenv("AZURE_AI_API_BASE") or os.getenv("LLM_ENDPOINT") or "").strip()
    api_key = (os.getenv("AZURE_AI_API_KEY") or os.getenv("LLM_API_KEY") or "").strip()
    if not api_base:
        raise EnvironmentError("Missing AZURE_AI_API_BASE (or LLM_ENDPOINT) in environment.")
    if not api_key:
        raise EnvironmentError("Missing AZURE_AI_API_KEY (or LLM_API_KEY) in environment.")
    return api_base, api_key


def _build_prompt(question: str, hits: Sequence[BillingSearchHit]) -> str:
    context_blocks = []
    for hit in hits[:8]:
        source = hit.source_hint or f"retrieved_result_{hit.rank}"
        context_blocks.append(f"Source: {source}\n{hit.text}")

    return "\n\n".join(
        [
            "Answer only from the retrieved Billing KB context.",
            "Use user-facing business language.",
            "Do not mention backend, APIs, code, database tables, controllers, repositories, or implementation details.",
            "If exact customer, invoice, charge, upload, or status state is required, say live platform data is required.",
            "Include source citations from the retrieved context where available.",
            f"Question: {question}",
            "Retrieved context:",
            "\n\n---\n\n".join(context_blocks),
        ]
    )


async def answer_with_azure_llm(question: str, hits: Sequence[BillingSearchHit]) -> str:
    if not hits:
        return "No relevant chunks were retrieved, so I cannot answer confidently."

    model, api_version = _resolve_azure_llm_model()
    api_base, api_key = _resolve_azure_base_and_key()
    prompt = _build_prompt(question, hits)

    response = await acompletion(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        api_base=api_base,
        api_key=api_key,
        api_version=api_version,
        temperature=0,
    )
    return (response.choices[0].message.content or "").strip()


async def run_query(
    *,
    question: str,
    top_k: int,
    query_type: str,
    dataset_name: str,
    collection_namespace: str,
    vector_db_url: str | None,
    vector_db_path: str | None,
) -> tuple[list[BillingSearchHit], str]:
    hits = await search_billing_kb(
        question,
        top_k=top_k,
        query_type=query_type,
        dataset_name=dataset_name,
        collection_namespace=collection_namespace,
        vector_db_url=vector_db_url,
        vector_db_path=vector_db_path,
    )
    answer = await answer_with_azure_llm(question, hits)
    return hits, answer


def render_retrieved_chunks(hits: Sequence[BillingSearchHit], show_raw: bool) -> None:
    st.subheader("Retrieved Chunks")
    if not hits:
        st.info("No chunks retrieved.")
        return

    for hit in hits:
        score = f"{hit.score:.4f}" if hit.score is not None else "n/a"
        source = hit.source_hint or "unknown_source"
        with st.expander(f"#{hit.rank} | score={score} | source={source}", expanded=(hit.rank == 1)):
            st.write(format_excerpt(hit.text, max_chars=1800))
            if show_raw:
                st.json(hit.raw)


def main() -> None:
    st.set_page_config(page_title="Billing KB Q&A", layout="wide")
    st.title("Billing KB Q&A")
    st.caption("Ask a question, retrieve chunks, and generate an Azure LLM answer grounded in retrieval.")

    with st.sidebar:
        st.header("Settings")
        top_k = st.slider("Top K chunks", min_value=1, max_value=20, value=10, step=1)
        query_type = st.selectbox("Query type", options=["CHUNKS", "RAG_COMPLETION"], index=0)
        dataset_name = st.text_input("Dataset name", value=BILLING_DATASET)
        collection_namespace = st.text_input("Collection namespace", value=BILLING_COLLECTION)
        vector_db_url = st.text_input("VECTOR_DB_URL override (optional)", value="")
        vector_db_path = st.text_input("VECTOR_DB_PATH override (optional)", value="")
        show_raw = st.checkbox("Show raw retrieved payload", value=False)

    question = st.text_area(
        "Your question",
        placeholder="e.g., Why did my transaction upload fail?",
        height=120,
    )

    if st.button("Ask", type="primary", use_container_width=True):
        if not question.strip():
            st.warning("Please enter a question.")
            return

        with st.spinner("Retrieving chunks and generating answer..."):
            try:
                hits, answer = asyncio.run(
                    run_query(
                        question=question.strip(),
                        top_k=top_k,
                        query_type=query_type,
                        dataset_name=dataset_name.strip() or BILLING_DATASET,
                        collection_namespace=collection_namespace.strip() or BILLING_COLLECTION,
                        vector_db_url=vector_db_url.strip() or None,
                        vector_db_path=vector_db_path.strip() or None,
                    )
                )
            except Exception as exc:
                st.error(f"Failed to run Q&A: {exc}")
                return

        st.subheader("Answer")
        st.write(answer or "No answer generated.")
        render_retrieved_chunks(hits, show_raw=show_raw)


if __name__ == "__main__":
    main()
