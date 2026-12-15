#!/usr/bin/env bash
# Runs every example once against the live API and MCP server, gently:
# about 24 requests with pauses between examples, well under the free limit
# of 60 requests a minute. Prints PASS or FAIL per check and exits non-zero
# when any check fails. Needs python3, node 18 or later, curl and jq.
set -uo pipefail
cd "$(dirname "$0")"

for tool in python3 node curl jq; do
  command -v "$tool" >/dev/null || { echo "test.sh needs $tool on PATH" >&2; exit 2; }
done
node -e 'process.exit(+process.versions.node.split(".")[0] >= 18 ? 0 : 1)' ||
  { echo "test.sh needs Node.js 18 or later (built-in fetch)" >&2; exit 2; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
failures=0

# check NAME PATTERN COMMAND...: run COMMAND, PASS if it succeeds and its
# output matches the extended regular expression PATTERN.
check() {
  local name=$1 pattern=$2 output
  shift 2
  echo "== $name"
  if output=$("$@" 2>&1) && grep -Eq -- "$pattern" <<<"$output"; then
    echo "PASS"
  else
    printf '%s\n' "$output" | tail -n 15
    echo "FAIL: expected output matching /$pattern/"
    failures=$((failures + 1))
  fi
}

decisions() {
  python3 -c 'import csv, sys; print(",".join(r["decision"] for r in csv.DictReader(open(sys.argv[1], encoding="utf-8"))))' "$1"
}

input=worksheet/supplier-entity-check-examples.csv
before=$(shasum -a 256 "$input")

check "bulk_match.py --dry-run sends nothing" "No request was sent" \
  python3 python/bulk_match.py --dry-run "$input"
check "bulk_match.py on the worked examples (7 requests)" "Wrote .*2 matched, 1 unresolved, 1 conflict" \
  python3 python/bulk_match.py "$input" -o "$tmp/checked.csv"
check "decisions match the worksheet's own examples" "^matched,unresolved,conflict,matched$" \
  decisions "$tmp/checked.csv"
check "the input file is unchanged" "^$before$" shasum -a 256 "$input"
sleep 5

check "node/lookup.mjs TESCO PLC (3 requests)" "00445790 \(national_registry_number GB" \
  node node/lookup.mjs "TESCO PLC" GB
sleep 5

check "curl/lookup.sh Marimekko (3 requests)" '"value": "0111316-2"' \
  ./curl/lookup.sh
sleep 5

check "mcp/mcp-over-http.mjs (4 MCP posts)" "Marimekko Oyj" \
  node mcp/mcp-over-http.mjs
sleep 5

check "sheets/test-code-gs.mjs (7 requests)" "All checks passed" \
  node sheets/test-code-gs.mjs

echo
if [ "$failures" -eq 0 ]; then
  echo "All checks passed."
else
  echo "$failures check(s) failed."
  exit 1
fi
