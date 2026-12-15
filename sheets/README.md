# Google Sheets custom functions

`Code.gs` adds three functions to a Google Sheets spreadsheet. They call the
free CompanyRegistryAPI.com API with Apps Script's `UrlFetchApp` and keep
answers in `CacheService` for six hours, so recalculating a sheet does not
spend the API's rate limit again.

| Function | Returns |
| --- | --- |
| `=COMPANY_SEARCH(query, [jurisdiction], [limit])` | A table: company ID, name, status and address country for each company whose name or registry number starts with `query`, in registry name order, ending with a "Powered by Coragrid" row. |
| `=COMPANY_ID_BY_NUMBER(number, jurisdiction)` | The company ID whose current registry number in the jurisdiction is `number`, or a sentence saying no record or several records hold it. |
| `=COMPANY_FIELD(company_id, field)` | One profile value as text. Fields: `name`, `status`, `register_status`, `legal_form`, `registry_number`, `jurisdiction`, `vat_number`, `lei`, `country_code`, `as_of_date`, `lifecycle`, `register_check`, `activity`. Empty when the register does not publish it. |

Invalid input and API errors are thrown, so the cell shows an error and
`IFERROR` works around it.

## Install

These steps follow Google's guide,
[Custom functions in Google Sheets](https://developers.google.com/apps-script/guides/sheets/functions#creating_a_custom_function)
(read on 15 December 2026):

1. Create or open a spreadsheet in Google Sheets.
2. Select **Extensions > Apps Script**.
3. Delete any code in the script editor, and paste the whole of
   [`Code.gs`](Code.gs).
4. At the top, click **Save**.
5. Back in the spreadsheet, click a cell, type
   `=COMPANY_SEARCH("TESCO STORES", "GB", 5)` and press Enter. The cell shows
   *Loading...*, then the table spills into the cells below and to the right,
   which must be empty.

Before typing registry numbers, select their column and choose
**Format > Number > Plain text**, so `00519500` stays `00519500`. If a number
arrives as a number, `COMPANY_ID_BY_NUMBER` refuses it rather than search
for `519500`.

Google's guide says custom functions "never ask users to authorize access to
personal data" and lists URL Fetch and Cache among the services they may use.

## A verification sheet

With the supplied number in column A (plain text) and the jurisdiction in
column B:

| | A | B | C | D | E |
| --- | --- | --- | --- | --- | --- |
| 1 | supplied_number | jurisdiction | company_id | register_name | register_number |
| 2 | 00519500 | GB | `=COMPANY_ID_BY_NUMBER(A2, B2)` | `=IFERROR(COMPANY_FIELD(C2, "name"), "")` | `=IFERROR(COMPANY_FIELD(C2, "registry_number"), "")` |

Compare column D with the name on the document yourself, as the
[worksheet](../worksheet/) describes, and show "Powered by Coragrid" on the
sheet. For more than a few dozen rows use the
[bulk matcher](../python/), which paces its requests.

## Limits to know

- A custom function call must finish within 30 seconds (Google's guide).
  `COMPANY_ID_BY_NUMBER` makes up to six requests, so it is the slowest.
- Each cell is a separate call and Sheets runs them in parallel. A sheet that
  fills 100 cells at once can pass the API's 60 requests a minute; the
  function waits once for a short `Retry-After` and otherwise shows the 429
  error. Recalculate later, or fill the column in batches.
- `UrlFetchApp` requests leave from Google's servers, not your computer, so
  the API's per-address limit may be shared with other Apps Script users.
  This was not tested.
- Google's quotas page lists 20,000 URL Fetch calls a day for consumer
  accounts and 100,000 for Workspace accounts.
- The cache holds an answer for at most 21,600 seconds (six hours) and may
  drop it earlier. Google's guide describes Cache in custom functions as
  "works, but not particularly useful", because Sheets already keeps a
  formula's result until its inputs change. Here it saves requests when the
  same lookup appears in several cells or a sheet is reopened.

## What was and was not verified

Apps Script cannot run outside Google, so
[`test-code-gs.mjs`](test-code-gs.mjs) runs `Code.gs` unchanged in Node.js
with small stand-ins for `UrlFetchApp` (a real HTTP request to the live
API), `CacheService` (enforcing Google's documented key, value and
expiration limits) and `Utilities`. Its output on 15 December 2026 at 23:32
UTC; `#ERROR!` is how the test prints a thrown error:

```text
$ node test-code-gs.mjs
ok   =COMPANY_SEARCH("TESCO STORES", "GB", 5)  [1 live request(s)]
     -> [["Company ID","Name","Status","Address country"],["co_4ea8j6fq56v3t3rbp4yx91dt5k","TESCO STORES LIMITED","active","GB"],["co_5tjqzgb62yazsytmg6tsqpxt55","TESCO STORES LIMITED","active","GB"],["Powered by Coragrid","","",""]]
ok   same formula again (recalculation)  [0 live request(s)]
     -> [["Company ID","Name","Status","Address country"],["co_4ea8j6fq56v3t3rbp4yx91dt5k","TESCO STORES LIMITED","active","GB"],["co_5tjqzgb62yazsytmg6tsqpxt55","TESCO STORES LIMITED","active","GB"],["Powered by Coragrid","","",""]]
ok   =COMPANY_ID_BY_NUMBER("00519500", "GB")  [2 live request(s)]
     -> "co_4ea8j6fq56v3t3rbp4yx91dt5k"
ok   =COMPANY_FIELD(<that ID>, "registry_number")  [0 live request(s)]
     -> "00519500"
ok   =COMPANY_FIELD(<that ID>, "name")  [0 live request(s)]
     -> "TESCO STORES LIMITED"
ok   =COMPANY_ID_BY_NUMBER(519500, "GB")  (a number cell)  [0 live request(s)]
     -> #ERROR! COMPANY_ID_BY_NUMBER: the number arrived as a number, so leading zeros may be lost. Format the cell as plain text and type the number again.
ok   =COMPANY_SEARCH("ab")  [0 live request(s)]
     -> #ERROR! COMPANY_SEARCH: the query must be 3 to 64 characters.
ok   =COMPANY_FIELD(<that ID>, "colour")  [0 live request(s)]
     -> #ERROR! COMPANY_FIELD: unknown field. Use one of: name, status, register_status, legal_form, registry_number, jurisdiction, vat_number, lei, country_code, as_of_date, lifecycle, register_check, activity
ok   =COMPANY_FIELD("co_00000000000000000000000009", "name")  [1 live request(s)]
     -> #ERROR! CompanyRegistryAPI 404 not_found: The requested resource was not found or is not visible.
ok   =COMPANY_ID_BY_NUMBER("0111316-2", "FI")  [2 live request(s)]
     -> "co_5gbg4rt7st92tkktw8ma0hq5fe"
ok   =COMPANY_FIELD(<that ID>, "legal_form")  [0 live request(s)]
     -> "Julkinen osakeyhtiö"
ok   =COMPANY_SEARCH("Marimekko", "FI")  after a synthetic 429, Retry-After: 1  [1 live request(s)]
     -> [["Company ID","Name","Status","Address country"],["co_5gbg4rt7st92tkktw8ma0hq5fe","Marimekko Oyj","active (Rekisterissä)","FI"],["co_6zpkv661rc8y4vnjabc8nqr01t","Marimekko Services Oy","active (Rekisterissä)","FI"],["Powered by Coragrid","","",""]]
ok   =COMPANY_SEARCH("Marimekko Services", "FI")  after a synthetic 429, Retry-After: 30  [0 live request(s)]
     -> #ERROR! CompanyRegistryAPI 429 rate_limited: The free API allows a bounded number of requests per minute per client; retry after 30 seconds. (Many cells looking up at once can pass the free limit of 60 requests a minute; recalculate later.)

All checks passed; 7 live request(s).
```

**Verified:** the functions' logic, the API requests they make and the
answers they return, the cache saving repeat requests, the readable errors,
the refusal of a number cell, identifiers returned as text, and the retry on
a 429 (the 429 responses were synthetic; the live API was not pushed over
its limit).

**Not verified:** anything inside Google. The code has not been run in Apps
Script or Sheets, so these are untested: whether Sheets shows a returned
`"00519500"` with its leading zeros, how a thrown error looks in the cell,
whether `UrlFetchApp` is ever asked for authorization, how Google's
`getAllHeaders()` spells header names (the code compares them ignoring
case), whether Apps Script's real `CacheService` behaves like the stand-in,
and whether the API answers Google's servers the same way as other clients.
The install steps and limits come from Google's documentation, read on 15
December 2026; the **Format > Number** menu is from Google's help page
[Format numbers in a spreadsheet](https://support.google.com/docs/answer/56470),
which does not name the **Plain text** item.
