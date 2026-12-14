# RKD — Research Knowledge Database

Development branch for a shared knowledge layer above CLRD, RRL and Mechanism Library.
The existing bibliographic catalogs are read-only inputs. This branch is public.
No unpublished research ideas, restricted abstracts, article texts, credentials, or private knowledge records may be committed here.

## V0.1: local searchable index and evidence contract

- Import the three libraries, preserving catalog membership, venue, ranking and identifiers.
- Group only consistent strong identities; uncertain duplicates remain separate.
- Keep knowledge fields empty until evidence is available. Missing is not a negative result.
- Store field-level evidence: paper ID, field, value, source URL, locator (page/section or abstract), source version, scope, claim type, extractor, and review status.
- Distinguish author-reported claims from extractor inference; distinguish abstract-only from full-text evidence.
- Never call abstract-only inference full-text verification.
- Public GitHub CI builds an ephemeral SQLite index and probes abstract availability; it publishes aggregate diagnostics only. No text or database artifact is uploaded.

## Local/private usage

From the repository root, using Python 3 with SQLite FTS5:

```bash
python rkd/rkd.py --db /your/private/path/rkd.sqlite build
python rkd/rkd.py --db /your/private/path/rkd.sqlite probe --limit 40
python rkd/rkd.py --db /your/private/path/rkd.sqlite search 'prototype AND learning'
python rkd/rkd.py --db /your/private/path/rkd.sqlite ingest /your/private/path/knowledge.jsonl
```

The last command imports independently extracted JSONL fields. It is not an LLM extraction engine.
Keep the database and extracted knowledge outside the public checkout. Abstract storage requires appropriate rights; lawful access alone is not permission to redistribute.

Example input (fictional, not a paper record):

```json
{"paper_id":"actual-id-from-index","field":"research_gap","value":"A concise independently written paraphrase.","source_url":"https://example.org/paper","locator":"Introduction, p. 2","scope":"full_text","status":"candidate","claim_type":"author_reported","extractor":"manual-v1","source_version":"publisher-version"}
```

Supported fields: abstract, research_problem, research_question, research_gap, motivation, key_insight, novelty, contributions, methodology, core_mechanism, assumptions, problem_setting, datasets, backbones, baselines, key_findings, limitations, future_work, conclusion.

Next: legal source retrieval, version-aware identity reconciliation, a private persistence target, a calibrated language-model extraction adapter, evaluation against manually verified papers, then resumable large-scale extraction. Keyword retrieval is implemented; semantic retrieval is not yet implemented.

Catalog snapshot in this branch is not continuously updated; a private production pipeline should import the latest clrd-automation revision and keep revision provenance. Identity grouping is deliberately conservative and can leave duplicate works unresolved.
