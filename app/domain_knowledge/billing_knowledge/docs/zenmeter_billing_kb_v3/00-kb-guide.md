---
title: Billing KB MVP Guide
doc_type: guide
domain: knowledge_base
related_domains: [retrieval, qdrant, cognee]
keywords: [billing kb, retrieval, qdrant, cognee, chunking, citations]
---

# Billing KB MVP Guide

This compact knowledge base is the canonical source for the standalone retrieval prototype. It is designed for Cognee chunking/entity extraction and Qdrant embedding search.

## What The KB Should Answer

The billing KB should help users understand the billing platform without exposing internal implementation details. It should answer:

| Question type | Example | Best source |
|---|---|---|
| Concept | What is an item master? | Entity pages |
| Workflow | How do I create a charge? | Workflow sections |
| Field or parameter | What does Unit Amount mean? | Field sections |
| Calculation | How is a charge calculated? | Calculation sections |
| UI navigation | Where do I select parent customer? | UI navigation flow sections |
| Troubleshooting | Why is my charge pending? | Troubleshooting sections |
| Example | Show tiered pricing example. | Example sections |

## MVP Retrieval Assumption

The prototype should ingest this compact folder only. Older detailed source files can remain for audit or comparison, but they should not be indexed in the MVP unless explicitly included.

Recommended retrieval flow:

```text
User question
Qdrant semantic search over compact chunks
Cognee entities and relationships for context expansion
Top cited chunks passed to the answering model
Answer only from retrieved context
```

## Chunking Guidance

Use Markdown headings as chunk boundaries. Each chunk should inherit frontmatter metadata plus the page title and section path.

Do not index `Related Sources` sections as answer context. These are navigation aids, not direct answers.

When a section is very short, merge it with the nearest parent section. Field sections are intentionally written as standalone chunks because users often ask about one parameter at a time.

For the MVP, keep chunks retrieval-first:

| Rule | Why it matters |
|---|---|
| One chunk should answer one user intent. | Avoids mixing setup, calculation, troubleshooting, and UI navigation in the same retrieval result. |
| Prefer tables for fields, states, and comparisons. | Embeddings retrieve compact structured facts better than long prose. |
| Keep repeated lifecycle reminders short. | Some repetition helps retrieval, but duplicate paragraphs dilute ranking. |
| Put examples near the rule they demonstrate. | Retrieved chunks should contain both the rule and a usable example. |
| Avoid backend names unless they clarify user-facing behavior. | Users ask platform questions, not implementation questions. |
| Split only when the subtopic can be searched independently. | Over-splitting creates context loss; under-splitting creates noisy chunks. |

Recommended chunk targets:

| Content type | Target shape |
|---|---|
| Concept definition | 1 short paragraph plus key behavior bullets. |
| Field reference | Field table with required/optional, meaning, impact, example. |
| UI flow | Navigation path, steps, field table, validation notes. |
| Calculation playbook | Required inputs, formula, ask-if-missing, worked example. |
| Troubleshooting | Symptom, likely cause, next check, safe action. |

Avoid adding long explanatory paragraphs unless they contain facts that should be retrieved directly. If a sentence does not help answer a likely user question, remove it.

## Required Metadata

Every indexed chunk should carry:

| Metadata | Meaning |
|---|---|
| `title` | Page title. |
| `doc_type` | Guide, overview, entity, workflow, reference, troubleshooting, or example. |
| `domain` | Main billing domain. |
| `related_domains` | Other domains that may be useful for expansion. |
| `keywords` | Synonyms and user-facing terms for retrieval. |
| `source_file` | Markdown path for citation. |
| `section_path` | Heading path inside the file. |

## Answering Rules

The assistant should:

- Prefer user-facing business explanations over implementation detail.
- Explain required vs optional fields when the question is about parameters.
- Include calculation formulas when the question is about amount derivation.
- Include next checks when the question is about an issue.
- Cite the source file or section used.
- Say when live platform data is needed to confirm the exact customer, charge, invoice, or upload state.
