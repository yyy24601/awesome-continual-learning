# RRL and Mechanism Library (v1.0)

Companion bibliographic index for continual learning research. Core CLRD remains independently maintained.

- RRL: related learning paradigms, e.g., multi-task learning, few-shot learning, meta-learning, transfer learning and domain adaptation.
- Mechanism: reusable mathematical, statistical and algorithmic mechanisms, e.g., transferability estimation, prototype estimation, metric learning, gradient conflicts, expert routing, parameter-efficient adaptation, representation similarity, uncertainty, covariance, optimal transport and compression.

The 25-topic registry (`topics.json`) assigns priorities and public generic scientific problems, not private project hypotheses. A paper may belong to multiple topics and libraries. Original seed rows remain unchanged. Bibliographic identities are consolidated by compatible normalized titles and identifiers; conflicting titles/identifiers remain candidates. Links to CLRD require compatible identifiers and titles. Topic membership is a retrieval hint rather than a scientific assessment.

## Sources and current coverage
- `data/rrl_seed.jsonl` and `data/mechanism_seed.jsonl`: bibliographic candidates from 16 upstream README snapshots, with repo/blob/line provenance.
- `data/anchor_seed.jsonl`: 44 foundational candidates, prioritized for exact verification.
- `data/*_sources.json`: import coverage and unparsed scholarly-link rows. Unparsed entries are not silently described as imported.
- `data/catalog.jsonl`: consolidated candidate records.
- `COVERAGE.md`, `data/status.json`: actual counts, unresolved identities and API failures.
- `data/discovery_history.jsonl`: attempted windows and cap/completion flags, not proof of exhaustive retrieval.

## Commands
Run from the repository root:
```sh
python -m unittest discover -s clrd/related -p 'test_*.py' -v
python clrd/related/library.py search "transferability" --limit 20
python clrd/related/library.py search "prototype" --library Mechanism --verified
python clrd/related/library.py search "gradient conflict" --topic gradient-conflict
python clrd/related/library.py refresh --arxiv-limit 0 --crossref-limit 0
python clrd/related/library.py refresh --discover --arxiv-limit 150 --crossref-limit 25
```

The cross-library search uses titles and provisional topic tags, not full text or embeddings. Exact metadata verification does not establish relevance, reproducibility or novelty. Use primary papers and cited equations before asserting a research gap. Discovery rotates through topics, queries recent and historical windows, uses arXiv and Crossref, and retains explicit incomplete/error records. Broad topics can overwhelm narrow ones; topic-specific queries and priority rotation are preferred. No minimum venue rank, no paid services, no LLM calls. Historical capped queries require further subdivision/retries. Upstream seed parsing is a one-time snapshot in this version, not yet a periodic re-import.

## Research use
1. Formulate the scientific problem independently of its learning setting.
2. Retrieve CLRD for prior continual-learning methods and RRL/Mechanism for alternative methods.
3. Examine assumptions (old data, labels, task identity, gradients, joint training, compute), equations, evidence, and transfer limitations in primary sources.
4. Search forward/backward citations and additional scholarly databases.
5. Store unpublished concepts, experiment designs and novelty audits privately. This repository is public; never place private work here.

No database can certify that a scientific idea is unprecedented.
