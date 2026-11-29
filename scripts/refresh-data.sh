#!/bin/sh
# The data refresh: feeds -> provisional outfalls -> reaches -> status -> charts -> export -> tally -> R2 current/.
# Run from the repository root by the GitHub Actions workflow or by hand. A PAUSE file stops it (skipped=1); a lock directory
# keeps runs from overlapping (a lock older than two hours is treated as stale). The site is built elsewhere from
# the files uploaded to R2. Log: data/build/refresh.log (not in git).
# Exit 1 when the refresh or the export failed, or the export is blocked: the workflow then publishes no export
# (state/out.tar.gz) and saves no state, so a partial run never replaces the last good one.
set -u
# Actions separates ingestion (the only phase with proxy capability) from build/upload.
PHASE=${1:-all}
case "$PHASE" in all|--ingest-only|--after-ingest) ;; *) echo "unknown refresh phase"; exit 2 ;; esac
cd "$(dirname "$0")/.." || exit 1
export FIXTURES=0   # research fixtures never reach the public files
# a run that stops at once (PAUSE, or another run's lock) did nothing: under GitHub Actions it says skipped=1, so the
# workflow publishes and saves nothing after it (SOL wave1 P2-9; the workflow checks R2 state/PAUSE before this)
skipped() { echo "$(date -u +%FT%TZ) $1"; [ -n "${GITHUB_OUTPUT:-}" ] && echo "skipped=1" >> "$GITHUB_OUTPUT"; exit 0; }
[ -f data/build/PAUSE ] && skipped paused
LOCK=data/build/refresh.lockdir
mkdir -p data/build
if ! mkdir "$LOCK" 2>/dev/null; then
  if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +120 2>/dev/null)" ]; then rmdir "$LOCK"; mkdir "$LOCK" || skipped locked; else skipped locked; fi
fi
# every feed and stage prints "timing: NAME SECONDS s" (scripts/timed.sh); the longest are listed again at the end
TIMINGS_FILE="$(pwd)/data/build/refresh-timings.tsv"
export TIMINGS_FILE
# The second Actions phase continues the same run; keep its ingestion/feed timings for the final summary.
if [ "$PHASE" != --after-ingest ]; then
  : > "$TIMINGS_FILE"
fi
summary() {
  [ -s "$TIMINGS_FILE" ] || return 0
  echo "timing summary, longest first (seconds; a stage includes the feeds and steps listed under it):"
  sort -t "$(printf '\t')" -k2,2nr "$TIMINGS_FILE" | head -n 20 | awk -F '\t' '{ printf "  %6d s  %s\n", $2, $1 }'
}
trap 'summary; rmdir "$LOCK" 2>/dev/null' EXIT
echo "===== $(date -u +%FT%TZ) refresh start"
python3 -I scripts/removal_list.py fetch || { echo "requested removals could not be restored; nothing published"; exit 1; }
case "$PHASE" in
  --ingest-only)
    make refresh "REFRESH_STAGES=obl-sync ingest" || { echo "ingest failed: nothing published"; exit 1; }
    echo "===== $(date -u +%FT%TZ) ingestion end"
    exit 0 ;;
  --after-ingest)
    # Defense in depth for manual invocations as well as the separate Actions step.
    unset WEBSHARE_API WEBSHARE_SOCKET
    make refresh "REFRESH_STAGES=provisional-outfalls reaches build charts export" ;;
  *) make refresh ;;
esac || { echo "make refresh failed: nothing uploaded; the workflow publishes no export and saves no state"; exit 1; }
unset WEBSHARE_API WEBSHARE_SOCKET
sh scripts/timed.sh tally make tally || echo "source tally failed"
sh scripts/timed.sh upload sh scripts/upload-current.sh || { echo "upload failed: the live files in R2 current/ were not all replaced (the export itself is good)"; echo "::warning::R2 current/ upload failed; see the log"; }
echo "===== $(date -u +%FT%TZ) refresh end"
