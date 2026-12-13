# Continual Learning Research Database (CLRD)

This directory extends the bibliography accompanying *Continual Learning: A Systematic Literature Review* (Neural Networks, DOI 10.1016/j.neunet.2025.108226). The published survey and original README are preserved.

## Quick start
- Python 3.10+ with SQLite FTS5; no third-party Python packages, GPU or paid LLM API.
- `python clrd/clrd.py refresh --offline` builds a catalog from the 606 historical entries and 2,501 upstream candidate records without networking.
- `python clrd/clrd.py search "prototype centroid calibration" --limit 30` returns JSON candidates.
- `python clrd/clrd.py refresh` imports public upstream README bibliographies, recent arXiv results and bounded Crossref enrichment. Set OPENALEX_API_KEY as an environment variable to enable OpenAlex. Never commit keys.
- `python clrd/clrd.py refresh --start 2025-01-01 --end 2025-01-31 --pages 5` requests a bounded historical interval. Repeat incomplete windows with smaller date ranges.

## Data contract
- data/legacy_seed.jsonl: immutable 606 numbered entries, with original README blob and row references; original citation counts per year are historical, not current.
- data/upstream_seed.jsonl: 2,501 raw candidate rows extracted from eight upstream README lists (nine inspected); overlaps and parser noise remain possible. Source blob and line are retained. The ninth list initially yielded zero rows and needs re-ingestion using the updated parser.
- data/catalog.jsonl: generated bibliography; provenance, identifiers, title, year, venue, code/paper links, preliminary title-based tags and analysis fields.
- data/status.json: retrieval window, source errors, pagination truncation and record counts. A successful script exit does not imply complete retrieval.
- Metadata verified means at least one metadata API returned a matching record; it does not certify peer review, relevance or novelty. Unverified candidates are retained. Missing analytical fields are null, never invented.
- Exact IDs and conservative title matching are provisional identity resolution. Conflicting identifiers and ambiguous cases need review. Preprints and final versions may require manual linking.
- Upstream import extracts factual bibliographic records only, with source repository, path, line, section and content hash. Do not copy upstream prose, abstracts or full text without appropriate permission. Parser coverage varies by source; zero results or a parsed source is not a completeness guarantee.
- Use the original survey taxonomy for reviewed classification; current keyword tags are provisional multi-label search aids, not replacements for the taxonomy.
- SQLite FTS5 is rebuilt in memory on demand; JSONL is the version-controlled source of truth.

## Automation and cost
Weekly standard GitHub Actions CPU runner, manually runnable; bounded requests and no LLM inference. Free OpenAlex key optional; do not enable paid usage without approval. Public workflow updates only bibliographic metadata, not private research ideas. Review status after each run; API failures, caps and inactivity may require manual intervention. Historical backfill, Semantic Scholar, DBLP, OpenReview, CVF, PMLR, BibTeX export and evidence-linked full-text analysis are future enhancements, not implemented in this starter.

## Novelty audit (private)
For each new idea, use a private repository or local document (never this public catalog):
1. Define the problem, assumptions, mechanisms and synonyms.
2. Retrieve candidate works with several distinct queries; extend to related fields, official proceedings, preprints and forward/backward citations.
3. Read the nearest full papers and compare actual equations, algorithms, experimental settings and limitations.
4. Record source URLs, page/section references, search date, query and unresolved gaps; separate author-stated limitations from our assessment.
5. Compare each component and combination in a matrix: method | problem | assumptions | mechanism | limitation | overlap | difference | evidence.
6. Repeat before submission. No search establishes absolute novelty.

The database is a discovery tool, not evidence that a proposed method is original.
