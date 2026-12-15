#!/usr/bin/env bash
# The three requests of the free CompanyRegistryAPI.com API, with curl and jq.
# Data: Powered by Coragrid. No API key.
#
#   ./lookup.sh                      Marimekko Oyj by Finnish Business ID
#   ./lookup.sh "TESCO PLC" GB       any name or registry number, optional jurisdiction
set -euo pipefail

base=${COMPANY_REGISTRY_API_BASE:-https://api.companyregistryapi.com}
q=${1:-0111316-2}
jurisdiction=${2:-}
[ $# -eq 0 ] && jurisdiction=FI

# GET a URL and print the body. On 429 or 503, wait for Retry-After and try
# again (twice at most); on any other error, print the problem document's
# code and detail and stop.
get() {
  local headers response status wait attempt
  headers=$(mktemp)
  for attempt in 1 2 3; do
    response=$(curl -sS -D "$headers" -w '\n%{http_code}' "$@")
    status=${response##*$'\n'}
    response=${response%$'\n'*}
    if [ "$status" = 200 ]; then
      rm -f "$headers"
      printf '%s\n' "$response"
      return
    fi
    wait=$(tr -d '\r' <"$headers" | awk -F': *' 'tolower($1) == "retry-after" { print $2 }')
    if [[ $status =~ ^(429|503)$ && $wait =~ ^[0-9]+$ && $wait -le 60 && $attempt -lt 3 ]]; then
      echo "HTTP $status: waiting $wait s as Retry-After asks" >&2
      sleep "$wait"
    else
      break
    fi
  done
  rm -f "$headers"
  jq -r '"Error \(.status) \(.code): \(.detail)"' <<<"$response" >&2 2>/dev/null ||
    echo "Error: HTTP $status" >&2
  exit 1
}

# 1. Search: the start of a name or registry number, in registry name order.
search=(-G "$base/v1/search" --data-urlencode "q=$q" -d limit=5)
[ -n "$jurisdiction" ] && search+=(-d "jurisdiction=$jurisdiction")
page=$(get "${search[@]}")
echo "Search results for '$q':"
jq -r '.data[] | "  \(.id)  \(.name // "")  \(.company_status.category? // .company_status // "")"' <<<"$page"
id=$(jq -r '.data[0].id // empty' <<<"$page")
if [ -z "$id" ]; then
  echo "  No company matches. That does not prove none exists."
  exit 0
fi

# 2. The first result's profile. Registry identifiers appear only here.
echo
echo "Profile of $id (the first result: check it is the company you mean):"
get "$base/v1/companies/$id" | jq '.data | {name, company_status, legal_form,
  identifiers, as_of_date, register_check}'

# 3. Current officers, where the register publishes them.
echo
echo "Current officers:"
get "$base/v1/companies/$id/officers" | jq -r '
  (if .data == [] then "  none returned" else
    .data[] | "  \(.name)  \((.roles // []) | join(", "))" end),
  (if .has_more then "  (the register lists more)" else empty end),
  "", .attribution'
