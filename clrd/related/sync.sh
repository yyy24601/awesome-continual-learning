#!/usr/bin/env bash
set -euo pipefail
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git add clrd/related/COVERAGE.md
for f in catalog_shards catalog_index.json pages bulk_state.json bulk_status.json status.json source_recovery.jsonl source_recovery_state.json; do
  if [ -e "clrd/related/data/$f" ]; then git add -A -- "clrd/related/data/$f"; fi
done
if git diff --cached --quiet; then exit 0; fi
git commit -m "${1:-Update related research bibliography}"
for attempt in 1 2 3; do
  git fetch origin clrd-automation
  if ! git rebase FETCH_HEAD; then
    git rebase --abort
    echo 'Concurrent generated data conflict; preserving local checkpoint and failing safely.'
    exit 1
  fi
  if git push origin HEAD:refs/heads/clrd-automation; then exit 0; fi
  sleep 5
done
echo 'Push retries exhausted; preserve workflow artifact.'
exit 1
