#!/usr/bin/env bash
# The guardrail: the German benchmark artefacts must be byte-for-byte unchanged.
#
# The fixed-window EV family is added to the WEAVE studies only. The German studies
# (31, f, 14, 6, the first estimate, the herding feedback, the FeederBW artefacts)
# must not move by so much as a byte: they are the project's pinned benchmarks.
#
# Usage:  scripts/check_german_unchanged.sh [reference]
#   reference defaults to HEAD. Pass a commit to compare against that instead.
#
# Exit code 0 = every German artefact is byte-identical; 1 = at least one moved.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

REF="${1:-HEAD}"

if ! git rev-parse --verify "$REF" >/dev/null 2>&1; then
  echo "FAIL: the reference '$REF' is not a commit in this repository." >&2
  exit 2
fi

# the German artefacts: every tracked file under outputs/ that is NOT one of the
# two Weave studies this change touches.
GERMAN_PATTERNS=(
  "outputs/study_31_balancing_group/"
  "outputs/study_f/"
  "outputs/study_14_real_battery_count/"
  "outputs/study_6_rebap_threshold/"
  "outputs/study_c/"
  "outputs/study_d/"
  "outputs/study_e/"
  "outputs/feederbw/"
  "outputs/first_estimate.csv"
  "outputs/herding_feedback.csv"
  "outputs/spread_curve.csv"
)
WEAVE_PATTERNS=(
  "outputs/study_20_weave_detector/"
  "outputs/study_29_false_alarms/"
  "outputs/study_29_flat_rate_family/"
  "outputs/study_30_population_timing/"
  "outputs/study_19_weave_dynamic_tariff/"
)

is_weave() {
  local path="$1" pat
  for pat in "${WEAVE_PATTERNS[@]}"; do
    [[ "$path" == "$pat"* ]] && return 0
  done
  return 1
}

# 1. every tracked artefact, and whether it moved
# (bash 3.2 on macOS has no mapfile, so the list is read with a plain loop)
#
# The NARRATIVE document (first_estimate_findings.md) is excluded on purpose: it is
# the write-up, and it has to grow when a new step lands. The benchmark ARTEFACTS
# are the CSV/JSON files the numbers are derived from, and those must not move.
tracked=()
while IFS= read -r f; do
  tracked+=("$f")
done < <(git ls-files outputs/)
changed=()
unchanged=0
skipped=0
docs=()
for f in "${tracked[@]}"; do
  case "$f" in
    *.md) docs+=("$f"); continue ;;
  esac
  if is_weave "$f"; then
    skipped=$((skipped + 1))
    continue
  fi
  if git diff --quiet "$REF" -- "$f"; then
    unchanged=$((unchanged + 1))
  else
    changed+=("$f")
  fi
done

echo "the reference is $REF"
echo "  tracked artefacts under outputs/: ${#tracked[@]}"
echo "  the narrative document (excluded, it must grow): ${#docs[@]}"
echo "  the Weave studies this change touches: $skipped (not compared here)"
echo "  byte-for-byte unchanged: $unchanged"

if [[ ${#changed[@]} -gt 0 ]]; then
  echo "  MOVED:"
  printf '    %s\n' "${changed[@]}"
  echo "FAIL: the German benchmarks are not byte-for-byte unchanged." >&2
  exit 1
fi

# 2. the German set must actually be non-empty, or the check is vacuous
german=0
for f in "${tracked[@]}"; do
  is_weave "$f" && continue
  case "$f" in
    *.md) continue ;;
  esac
  for pat in "${GERMAN_PATTERNS[@]}"; do
    [[ "$f" == "$pat"* ]] && { german=$((german + 1)); break; }
  done
done
echo "  the German set covered by this check: $german"
if [[ $german -eq 0 ]]; then
  echo "FAIL: the German set is empty, so this check would pass on anything." >&2
  exit 2
fi

echo "OK: every German benchmark artefact is byte-for-byte unchanged against $REF."
