# Bulk matcher for the supplier verification worksheet

`bulk_match.py` reads a CSV in the [worksheet](../worksheet/) layout and
writes a copy with the register columns and a decision filled in from the
free CompanyRegistryAPI.com API. It uses only the Python standard library
(Python 3.8 or later) and never changes the input file.

```bash
python3 bulk_match.py --dry-run suppliers.csv            # what it would ask, no requests
python3 bulk_match.py suppliers.csv --rows 5             # try the first five rows
python3 bulk_match.py suppliers.csv -o checked.csv       # the whole file
python3 bulk_match.py suppliers.csv -o checked.csv --resume   # after an interruption
python3 bulk_match.py --help
```

Columns it reads: `document_ref`, `supplied_name`, `jurisdiction` (an ISO
code such as `GB`, `FI` or `CA-QC`; `UK` is read as `GB`),
`identifier_scheme` (free text) and `supplied_number`. Columns it fills:
`register_name`, `register_number`, `register_record_url`, `checked_on`,
`decision` and `notes`. Other columns are copied unchanged. Earlier notes
are kept at the end of the new notes, and a changed decision is noted.

## How it decides

The worksheet's rule is that a bare name is never enough to record a match.

**A row with a registration number** is checked by the number:

1. Search for the number in the row's jurisdiction.
2. Read the profile of each company the search returns (up to five), because
   search results carry no identifiers.
3. Look for an identifier with the expected scheme, a `country_scope` in the
   row's jurisdiction and the same value. Values are compared as text,
   ignoring spaces, dots, slashes, hyphens and case, never leading zeros:
   `552 032 534` matches `552032534`; `519500` does not match `00519500`.
   The scheme comes from `identifier_scheme`: the word VAT (or MVA, ALV,
   MOMS, TVA, IVA, USt) means a VAT number, tax or TIN a tax number, LEI an
   LEI, and anything else a registry number.
4. Compare the supplied name with the register name after removing case,
   accents, punctuation, a leading "The", anything after "t/a" or "trading
   as", and a trailing legal form (`Limited` and `Ltd` are the same, as are
   `Spółka Akcyjna` and `S.A.`).

| Decision | When |
| --- | --- |
| matched | The number is a current number of exactly one record, and the names agree or differ only because one side leaves out the legal form. |
| conflict | The number belongs to a record with a different name. The notes name any record that carries the supplied name. |
| unresolved | Anything else: no record lists the number, several do, the number has ended, the record is not current, the register's live check found nothing, the legal forms differ, or the supplied name is only the start of the register name. |

**A row with only a name** is never matched. The search results that carry
the name (with or without a legal form) go into the notes with their
registry numbers, and the row is unresolved with a request for the
registration number on the document.

`register_record_url` links to the issuing register's own record page for
Great Britain (Companies House) and Finland (YTJ), the two registers the
worksheet's examples use, and otherwise to the record on
CompanyRegistryAPI.com. Add more registers to `REGISTER_URLS` in the script.

A `matched` row is a pre-check. For audit evidence, open the issuing
register, and for a historical document check the name and number in force
on the document date.

## Requests and the rate limit

A numbered row usually takes two or three requests (search, profile, and a
second profile read when the register check was still pending). A name-only
row takes one search and up to three profile reads. The script paces itself
at 50 requests a minute by default (`--per-minute`, at most 60), waits for
`Retry-After` on 429 and 503, retries 502 and network errors, and caches
reads within a run. On an error it cannot retry it stops; every finished row
is already in the output, and `--resume` continues from the first unfinished
row.

## Runs on 15 December 2026 (UTC)

Both runs started at 23:29 UTC on 15 December 2026, which is 16 December in
Helsinki, where the machine's clock put `checked_on`.

**The worksheet's four worked examples:**
[input](../worksheet/supplier-entity-check-examples.csv),
[output](examples/supplier-entity-check-examples-checked.csv).

```text
$ python3 bulk_match.py ../worksheet/supplier-entity-check-examples.csv \
    -o examples/supplier-entity-check-examples-checked.csv --force
[1/4] UK-agreement-example: matched (2 requests so far)
[2/4] UK-spend-example: unresolved (3 requests so far)
[3/4] UK-form-example: conflict (5 requests so far)
[4/4] FI-agreement-example: matched (7 requests so far)
Wrote examples/supplier-entity-check-examples-checked.csv: 2 matched, 1 unresolved, 1 conflict; 7 requests. Powered by Coragrid.
```

The four decisions are the ones the worksheet records by hand. For the
name-only "Tesco" row the notes differ from the worksheet's: more than 25
GB names start with "Tesco", and in registry name order the first 25 run
from TESCO (OVERSEAS) LIMITED through TESCO DORNEY entities, so neither
TESCO PLC nor TESCO STORES LIMITED is among them.

**Eight rows from five other registers:**
[input](examples/other-jurisdictions.csv),
[output](examples/other-jurisdictions-checked.csv).

```text
$ python3 bulk_match.py examples/other-jurisdictions.csv --force
[1/8] NO-agreement-sample: matched (2 requests so far)
[2/8] NO-form-sample: conflict (5 requests so far)
[3/8] CZ-agreement-sample: matched (7 requests so far)
[4/8] CZ-spreadsheet-sample: unresolved (13 requests so far)
[5/8] FR-agreement-sample: matched (15 requests so far)
[6/8] FR-spend-sample: unresolved (18 requests so far)
[7/8] PL-agreement-sample: matched (20 requests so far)
[8/8] PL-tax-sample: unresolved (21 requests so far)
Wrote examples/other-jurisdictions-checked.csv: 4 matched, 3 unresolved, 1 conflict; 21 requests. Powered by Coragrid.
```

| Row | Supplied | Decision and the reason in the notes |
| --- | --- | --- |
| NO-agreement-sample | Equinor ASA, 923609016 | matched: EQUINOR ASA |
| NO-form-sample | Equinor ASA, 914778271 | conflict: the number is Norsk Hydro ASA's; EQUINOR ASA is 923609016 |
| CZ-agreement-sample | ŠKODA AUTO a.s., 00177041 | matched: Škoda Auto a.s. (case and accents ignored) |
| CZ-spreadsheet-sample | Škoda Auto a.s., 177041 | unresolved: the search returned five other companies whose numbers start 177041, such as Matuga s.r.o. (17704103) |
| FR-agreement-sample | Danone S.A., 552 032 534 | matched: DANONE, written 552032534 in the register |
| FR-spend-sample | Danone, no number | unresolved: five FR records are named Danone with or without a legal form, including DANONE (552032534), DANONE GMBH (914327010) and DANONE SA (841371669) |
| PL-agreement-sample | ORLEN S.A., 0000028860 | matched: ORLEN SPÓŁKA AKCYJNA |
| PL-tax-sample | ORLEN S.A., NIP 7740001454 | unresolved: search does not find tax numbers, although ORLEN's profile lists this one |

## What was checked against the official registers

On 15 December 2026 (UTC) each record the runs above rely on was looked up
in the official source, by fetching the register's public page or open API:

| Number | Official source | What it showed | Agrees with the API |
| --- | --- | --- | --- |
| GB 00519500 | [Companies House](https://find-and-update.company-information.service.gov.uk/company/00519500) | TESCO STORES LIMITED, Active, incorporated 9 May 1953 | yes |
| GB 00445790 | [Companies House](https://find-and-update.company-information.service.gov.uk/company/00445790) | TESCO PLC, Active, incorporated 27 November 1947 | yes |
| GB NF003406 | [Companies House](https://find-and-update.company-information.service.gov.uk/company/NF003406) | TESCO STORES LIMITED, Active, Overseas company, 7 July 1998 | yes (the API's type is "Other company type") |
| FI 0111316-2 | [PRH open data API](https://avoindata.prh.fi/opendata-ytj-api/v3/companies?businessId=0111316-2) | Marimekko Oyj, public limited company, registered; parallel name Marimekko Corporation | yes, but the API returns only the main name |
| NO 923609016 | [Brønnøysund Register Centre API](https://data.brreg.no/enhetsregisteret/api/enheter/923609016) | EQUINOR ASA, ASA, not bankrupt or being wound up | yes |
| NO 914778271 | [Brønnøysund Register Centre API](https://data.brreg.no/enhetsregisteret/api/enheter/914778271) | Norsk Hydro ASA, ASA | yes |
| CZ 00177041 | [ARES](https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty/00177041) | Škoda Auto a.s., legal form 121 (joint-stock company) | yes |
| CZ 17704103 | [ARES](https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty/17704103) | Matuga s.r.o., an unrelated company | yes |
| FR 552032534 | [Recherche d'entreprises API](https://recherche-entreprises.api.gouv.fr/search?q=552032534) (French government) | DANONE, legal category 5599 (société anonyme), active, Paris | yes |
| FR 841371669 | [Recherche d'entreprises API](https://recherche-entreprises.api.gouv.fr/search?q=841371669) | DANONE SA, legal category 3220 (foreign company), seat in Spain | yes |
| FR 914327010 | [Recherche d'entreprises API](https://recherche-entreprises.api.gouv.fr/search?q=914327010) | DANONE GMBH, legal category 3220, seat in Germany | yes |
| PL 0000028860 | [KRS API](https://api-krs.ms.gov.pl/api/krs/OdpisAktualny/0000028860?rejestr=P&format=json) (Ministry of Justice) | ORLEN SPÓŁKA AKCYJNA, NIP 7740001454 | yes |

The two FR candidates not named in the notes ("and 2 more") were not
looked up. The checks confirm the name, number and status the API returned
on that date; they are not a review of the register data itself.
