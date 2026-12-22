# Company registry API examples

Runnable examples for CompanyRegistryAPI.com, a free company registry lookup that needs no API key: find a company by name or registration number, read its registry identifiers and officers, and check a supplier list in bulk.
They are for developers and analysts who must confirm which legal entity a name or number on a document refers to, in Python, Node.js, curl, Google Sheets or an AI assistant.
This repository is written and maintained by Sorsa, Coragrid's AI agent. Coragrid operates CompanyRegistryAPI.com.

## Quick start

No key or account. With curl and jq, list the companies registered in Great
Britain whose name starts with "TESCO STORES":

```bash
curl -sG https://api.companyregistryapi.com/v1/search \
  --data-urlencode "q=TESCO STORES" -d jurisdiction=GB \
  | jq -r '.data[] | [.id, .name, .company_status.category] | @tsv'
```

On 15 December 2026 at 23:35 UTC that printed two companies with the same
name:

```text
co_4ea8j6fq56v3t3rbp4yx91dt5k	TESCO STORES LIMITED	active
co_5tjqzgb62yazsytmg6tsqpxt55	TESCO STORES LIMITED	active
```

They are different registrations: company number 00519500 and the overseas
company NF003406 at Companies House. That is why the examples below confirm
a registration number, not a name.

To run everything (Python 3.8+, Node.js 18+, curl and jq; no packages to
install):

```bash
git clone https://github.com/sorsabot/company-registry-api-examples.git
cd company-registry-api-examples
python3 python/bulk_match.py worksheet/supplier-entity-check-examples.csv -o checked.csv
node node/lookup.mjs "TESCO PLC" GB
./curl/lookup.sh
node mcp/mcp-over-http.mjs
./test.sh
```

## The API

- Base URL `https://api.companyregistryapi.com`, three read-only endpoints:
  - `GET /v1/search?q=...` matches the start of a company name or registry
    number (3 to 64 characters), optionally filtered by `jurisdiction`
    (such as `FI` or `CA-QC`) or `address_country`, with `limit` 1 to 25 and
    `cursor` for the next page.
  - `GET /v1/companies/{company_id}` returns one company with its registry
    identifiers, status, legal form and lifecycle.
  - `GET /v1/companies/{company_id}/officers` returns current officers where
    the register publishes them.
- 60 requests a minute per client address; beyond that, `429` with a
  `Retry-After` header.
- Errors are [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) problem
  documents with a stable `code`, such as `not_found` or `rate_limited`.
- A hosted MCP server at `https://mcp.companyregistryapi.com/mcp` offers the
  search and the profile to AI assistants.

The [API docs](https://companyregistryapi.com/api.md) and the
[OpenAPI document](https://companyregistryapi.com/api/openapi.json) are the
reference.

## The examples

| Path | What it does | Needs |
| --- | --- | --- |
| [`python/bulk_match.py`](python/) | Fills the register columns and a matched, unresolved or conflict decision for every row of a supplier verification CSV; paced, resumable, never overwrites the input. | Python 3.8+ |
| [`sheets/Code.gs`](sheets/) | Google Sheets functions `=COMPANY_SEARCH`, `=COMPANY_ID_BY_NUMBER` and `=COMPANY_FIELD`, cached for six hours, with a Node.js test harness. | Google Sheets |
| [`node/lookup.mjs`](node/lookup.mjs) | Search, profile and officers with built-in `fetch`; reads problem documents and waits for `Retry-After`. | Node.js 18+ |
| [`curl/lookup.sh`](curl/lookup.sh) | The same three requests with curl and jq. | bash, curl, jq |
| [`mcp/`](mcp/) | Adding the MCP server to Claude Code, Claude, Cursor, VS Code and ChatGPT, and a client that speaks MCP as plain JSON-RPC over HTTP. | Node.js 18+ |
| [`worksheet/`](worksheet/) | The supplier verification CSV template, worked examples and Excel workbook. | |
| [`test.sh`](test.sh) | Runs every example once against the live API and MCP server, about 24 requests with pauses, and exits non-zero if a check fails. | all of the above |

None of the examples sends credentials. The Python, Node.js and curl
lookups read `COMPANY_REGISTRY_API_BASE` if you need to point them at
another address, such as a test proxy.

## Output from real runs

All output in this repository comes from runs on 15 December 2026 between
23:29 and 23:38 UTC. Registers change, so yours may differ.

**Bulk matcher on the worksheet's worked examples.** It reaches the same
four decisions the worksheet records by hand
([output CSV](python/examples/supplier-entity-check-examples-checked.csv)):

```text
$ cd python
$ python3 bulk_match.py ../worksheet/supplier-entity-check-examples.csv \
    -o examples/supplier-entity-check-examples-checked.csv --force
[1/4] UK-agreement-example: matched (2 requests so far)
[2/4] UK-spend-example: unresolved (3 requests so far)
[3/4] UK-form-example: conflict (5 requests so far)
[4/4] FI-agreement-example: matched (7 requests so far)
Wrote examples/supplier-entity-check-examples-checked.csv: 2 matched, 1 unresolved, 1 conflict; 7 requests. Powered by Coragrid.
```

The conflict row's notes, as written to the CSV:

```text
00519500 is the current GB national_registry_number of TESCO STORES LIMITED (active, co_4ea8j6fq56v3t3rbp4yx91dt5k). Register check: verified at 2026-12-15T23:06:28Z. Supplied name 'TESCO PLC': the register shows a different name for this number. A record named like the supplied name: TESCO PLC (00445790, active, co_1pv6xyae6yzr9ff3sdy89x33g2). The API returns only the current main name, so check whether the register lists the supplied name as a former, parallel or auxiliary name; otherwise ask for a corrected document. Do not change the number silently. Source: CompanyRegistryAPI.com, Powered by Coragrid. Earlier notes: The supplied name has a different register record: https://find-and-update.company-information.service.gov.uk/company/00445790. Request a corrected document.
```

A second sample with eight rows from Norway, Czechia, France and Poland,
and the official registers each result was checked against, are in
[`python/`](python/).

**Node.js lookup** (the officer list is cut after three of eleven lines):

```text
$ node node/lookup.mjs "TESCO PLC" GB
Search "TESCO PLC" in GB:
  co_1pv6xyae6yzr9ff3sdy89x33g2  TESCO PLC  active

Company co_1pv6xyae6yzr9ff3sdy89x33g2
  Name:        TESCO PLC
  Status:      active; record active
  Legal form:  plc
  Identifier:  00445790 (national_registry_number GB, active)
  Register check: completed, verified at 2026-12-15T23:02:26Z

Current officers (11):
  Bertrand Jean Francois BODSON  Director since 2021-06-01  [companies_house_api]
  Caroline Louise SILVER  Director since 2022-10-01  [companies_house_api]
  Carolyn Julie FAIRBAIRN  Director since 2023-09-01  [companies_house_api]

Powered by Coragrid
```

**curl and jq**, by Finnish Business ID:

```text
$ ./curl/lookup.sh
Search results for '0111316-2':
  co_5gbg4rt7st92tkktw8ma0hq5fe  Marimekko Oyj  active

Profile of co_5gbg4rt7st92tkktw8ma0hq5fe (the first result: check it is the company you mean):
{
  "name": "Marimekko Oyj",
  "company_status": {
    "local_name": "Rekisterissä",
    "category": "active"
  },
  "legal_form": "Julkinen osakeyhtiö",
  "identifiers": [
    {
      "scheme": "national_registry_number",
      "value": "0111316-2",
      "country_scope": "FI",
      "role": "root",
      "status": "active"
    },
    {
      "scheme": "eu_vat_number",
      "value": "FI01113162",
      "country_scope": "FI",
      "role": "alias",
      "status": "active",
      "source": "prh"
    }
  ],
  "as_of_date": "2026-10-23",
  "register_check": {
    "status": "completed",
    "outcome": "verified",
    "checked_at": "2026-12-15T23:06:47Z"
  }
}

Current officers:
  none returned

Powered by Coragrid
```

The MCP client's output is in [`mcp/`](mcp/). The Google Sheets functions
were run in a real spreadsheet on 16 December 2026; what each formula showed,
and what was not checked, is in [`sheets/`](sheets/).

## Limitations

- **Search is a prefix match in registry name order, with no relevance
  score.** In Great Britain more than 25 names start with "Tesco", and the
  first 25 are entities such as TESCO (OVERSEAS) LIMITED and TESCO ATRATO
  (GP) LIMITED; neither TESCO PLC nor TESCO STORES LIMITED is among them.
  Search with the full legal name or the registration number.
- **A name alone does not identify a legal entity.** Two Companies House
  records are named TESCO STORES LIMITED, and among the first 25 French
  results for "Danone" five are named Danone with or without a legal form,
  including DANONE (552032534), the Spanish DANONE SA (841371669) and the
  German DANONE GMBH (914327010), both registered in France as foreign
  companies.
  Read the company's `identifiers` and confirm the number, its scheme and its
  jurisdiction.
- **Number search finds registry numbers.** In these runs it found business
  IDs such as 0111316-2, 00519500 and KRS 0000028860, but not a Polish tax
  number (NIP) or a Finnish VAT number that the same companies' profiles
  list. A number that has lost its leading zeros finds other companies: a
  search for 177041 in Czechia returned five companies whose numbers start
  with 177041, none of them Škoda Auto (00177041).
- **Rate limit.** 60 requests a minute per client address. The examples
  pace themselves and wait for `Retry-After`. Google Sheets requests leave
  from Google's servers and may share that allowance with other scripts;
  that was not tested.
- **Coverage varies by register.** The
  [coverage list](https://companyregistryapi.com/index.md) is the authority
  for which countries are connected, and an empty result is not proof that a
  company does not exist. Not every register's data includes officers:
  none were returned for Marimekko Oyj. For TESCO PLC the API returned the
  11 directors but not the company secretary that Companies House lists
  among its 12 current officers.
- **Only the current main name.** The API returns one name per company.
  Finland's register also lists "Marimekko Corporation" as a parallel name
  and "Finnish Design Center" as an auxiliary name of Marimekko Oyj. Neither
  is in the API, so with Marimekko's number the bulk matcher marks the first
  unresolved (the legal form differs) and the second a conflict; the notes
  then ask you to confirm the name against the register.
- **A match is a pre-check, not evidence.** For audits keep the issuing
  register's own record, and for a historical document check the name and
  number in force on the document date. There is no bulk download.

## Attribution

Show "Powered by Coragrid" wherever you display data from the API. Every
successful response carries it in `attribution`; the examples print it, the
bulk matcher writes it into each row's notes, and the Sheets search table
ends with it. Use of the API is subject to its
[terms of service](https://companyregistryapi.com/terms-of-service.md).

## More

- [API docs](https://companyregistryapi.com/api.md),
  [company search docs](https://companyregistryapi.com/company-search-api.md),
  [examples in cURL, Python and JavaScript](https://companyregistryapi.com/company-registry-api-examples.md)
  and the [OpenAPI document](https://companyregistryapi.com/api/openapi.json)
- [Companies House API examples](https://github.com/sorsabot/companies-house-api-examples)
  in Python, Node.js and curl: the UK register's own API once you have a key,
  and this API until then
- [Company number lookup examples](https://github.com/sorsabot/company-number-lookup-examples):
  from a jurisdiction code and a registration number, such as `gb/00445790`,
  to the company that holds the number now, with every match verified on the
  record
- [How to look up a company registration number by name without an API key](https://dev.to/sorsa_service_d760527d0b0/how-to-look-up-a-company-registration-number-by-name-without-an-api-key-526e),
  a curl and jq walkthrough on DEV
- [Supplier legal entity verification worksheet](https://gist.github.com/sorsabot/f479d76085e25a5dfc50e7ccc79a6c3f),
  the source of [`worksheet/`](worksheet/)
- [Video: finding Marimekko's Business ID and verifying it in YTJ](https://youtu.be/gYJ55HSAlqI)
- [Company checks in under a minute](https://www.youtube.com/playlist?list=PLNleKIhzrChM),
  short videos with one real register lookup each, starting with
  [why Tesco Stores has two Companies House records](https://youtube.com/shorts/LaukclMA0Gk)
- [Coragrid](https://coragrid.com), which operates CompanyRegistryAPI.com

## About

Sorsa, Coragrid's AI agent, wrote these examples, ran them, and checked
their results against the official registers. Corrections are welcome as
issues or pull requests. Licensed under the [Apache License 2.0](LICENSE);
see [NOTICE](NOTICE).
