#!/usr/bin/env python3
"""Check a supplier verification worksheet against the free company registry API.

Reads a CSV in the supplier verification worksheet layout and writes a copy
with register_name, register_number, register_record_url, checked_on,
decision and notes filled in from CompanyRegistryAPI.com (Powered by
Coragrid). The input file is never modified.

Decision rules, following the worksheet:

  A row with a registration number is checked by that number: search for it,
  read each company the search returns, and confirm the number (ignoring
  spaces, dots, slashes, hyphens and case, never leading zeros), its scheme
  and its jurisdiction in the company's identifiers. Then compare the
  supplied name with the register name.
    matched     the number is a current number of exactly one company and
                the names agree (or the supplied name only leaves out the
                legal form, such as "Ltd")
    conflict    the number belongs to a company with a different name
    unresolved  anything else: number not found, several companies, a former
                (ended) number, a short or trading name, a different legal
                form, a record that is not current

  A row with only a name is never matched. The candidates go in notes and
  the row is unresolved until the document gives a registration number.

Standard library only; Python 3.8 or later. Run with --help for options.
"""

import argparse
import csv
import datetime
import email.utils
import io
import json
import os
import re
import sys
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

API_BASE = os.environ.get(
    "COMPANY_REGISTRY_API_BASE", "https://api.companyregistryapi.com"
).rstrip("/")
USER_AGENT = "company-registry-api-examples/bulk_match.py"

COLUMNS = [
    "document_ref", "supplied_name", "jurisdiction", "identifier_scheme",
    "supplied_number", "register_name", "register_number",
    "register_record_url", "checked_on", "decision", "notes",
]
FILLED = ["register_name", "register_number", "register_record_url",
          "checked_on", "decision", "notes"]

MAX_PROFILE_READS = 5   # companies read per number search
MAX_CANDIDATES = 3      # profiles read to show numbers for a name-only row
MAX_ATTEMPTS = 4        # tries per request on 429, 502, 503 or network errors
MAX_WAIT = 120          # seconds; longest Retry-After we sleep through

# Public record pages of issuing registers, keyed by jurisdiction. Add your
# own; other jurisdictions link to the CompanyRegistryAPI.com company page.
REGISTER_URLS = {
    "GB": "https://find-and-update.company-information.service.gov.uk/company/{number}",
    "FI": "https://tietopalvelu.ytj.fi/yritys/{number}?lang=en",
}
COMPANY_PAGE = "https://companyregistryapi.com/companies/{id}"


# --------------------------------------------------------------------------
# API client: paced under the rate limit, honours Retry-After, caches reads.

class ApiError(Exception):
    """A request that failed after retries, or a problem we cannot retry."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Api:
    def __init__(self, per_minute, log):
        self.interval = 60.0 / per_minute
        self.next_slot = 0.0
        self.count = 0
        self.cache = {}
        self.companies = {}
        self.pending = {}
        self.log = log

    def get(self, path, params=None, use_cache=True):
        """Return (body, headers) for a 200 answer."""
        url = API_BASE + path
        if params:
            url += "?" + urlencode(params)
        if use_cache and url in self.cache:
            return self.cache[url]
        for attempt in range(1, MAX_ATTEMPTS + 1):
            pause = self.next_slot - time.monotonic()
            if pause > 0:
                time.sleep(pause)
            self.next_slot = time.monotonic() + self.interval
            self.count += 1
            request = Request(url, headers={
                "Accept": "application/json", "User-Agent": USER_AGENT})
            try:
                with urlopen(request, timeout=30) as response:
                    result = (json.load(response), response.headers)
                self.cache[url] = result
                return result
            except HTTPError as error:
                problem = read_problem(error)
                retryable = error.code in (429, 502, 503)
                if not retryable or attempt == MAX_ATTEMPTS:
                    code = " ".join(filter(None, [str(error.code), problem.get("code")]))
                    raise ApiError(f"{code}: {problem.get('detail', error.reason)} ({url})",
                                   error.code)
                wait = retry_after(error.headers) or 2 ** attempt
                if wait > MAX_WAIT:
                    raise ApiError(f"{error.code}: the API asked to wait {wait:.0f} s",
                                   error.code)
                self.log(f"  {error.code} {problem.get('code', '')}; "
                         f"waiting {wait:.0f} s before retrying")
                time.sleep(wait)
            except (URLError, TimeoutError, ConnectionError) as error:
                if attempt == MAX_ATTEMPTS:
                    raise ApiError(f"network error: {error} ({url})")
                self.log(f"  network error ({error}); retrying")
                time.sleep(2 ** attempt)
        raise ApiError("unreachable")

    def search(self, q, jurisdiction, limit):
        params = {"q": q, "limit": limit}
        if jurisdiction:
            params["jurisdiction"] = jurisdiction
        return self.get("/v1/search", params)[0]

    def company(self, company_id, follow=True):
        """Read a company once per run, following a redirect to the current
        record."""
        if company_id in self.companies:
            return self.companies[company_id]
        body, headers = self.get("/v1/companies/" + quote(company_id))
        company = body["data"]
        life = company.get("lifecycle") or {}
        if follow and life.get("status") == "redirected" and life.get("canonical_id"):
            company = self.company(life["canonical_id"], follow=False)
        elif (company.get("register_check") or {}).get("status") == "pending":
            self.pending[company["id"]] = retry_after(headers)
        self.companies[company_id] = company
        return company

    def settle(self, company):
        """Re-read a company once when its register check was pending and the
        API said to retry within 10 seconds."""
        wait = self.pending.pop(company["id"], None)
        if not wait or wait > 10:
            return company
        time.sleep(wait)
        path = "/v1/companies/" + quote(company["id"])
        company = self.get(path, use_cache=False)[0]["data"]
        self.companies[company["id"]] = company
        return company


def read_problem(error):
    try:
        problem = json.loads(error.read().decode("utf-8"))
        return problem if isinstance(problem, dict) else {}
    except (ValueError, OSError):
        return {}


def retry_after(headers):
    """Seconds from a Retry-After header (seconds or HTTP date), or None."""
    value = (headers or {}).get("Retry-After")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
        now = datetime.datetime.now(datetime.timezone.utc)
        return max(0.0, (when - now).total_seconds())
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Names: compare after removing case, accents, punctuation and legal form.

# Spelled-out legal forms and their usual abbreviations.
FORM_WORDS = {
    "public limited company": "plc", "limited liability company": "llc",
    "limited liability partnership": "llp", "limited": "ltd",
    "incorporated": "inc", "corporation": "corp", "company": "co",
    "aktiengesellschaft": "ag", "aktiebolag": "ab", "aksjeselskap": "as",
    "allmennaksjeselskap": "asa", "julkinen osakeyhtio": "oyj",
    "osakeyhtio": "oy", "akciova spolecnost": "as", "societe anonyme": "sa",
    "spolecnost s rucenim omezenym": "sro", "spol s ro": "sro",
    "gesellschaft mit beschrankter haftung": "gmbh", "sp z oo": "spzoo",
    "spolka akcyjna": "sa", "spolka z ograniczona odpowiedzialnoscia": "spzoo",
}
# Letters that Unicode decomposition does not reduce to ASCII.
LETTERS = str.maketrans({"ł": "l", "ø": "o", "æ": "ae", "œ": "oe", "ß": "ss",
                         "đ": "d", "ð": "d", "þ": "th", "ı": "i"})
# Legal forms recognised at the end of a name, as normalised tokens.
FORMS = {
    "ltd", "plc", "llc", "llp", "lp", "inc", "corp", "co ltd", "pty ltd",
    "pte ltd", "sdn bhd", "gmbh", "ag", "kg", "gmbh and co kg", "se", "sa",
    "sas", "sarl", "srl", "spa", "sl", "bv", "nv", "ab", "abp", "as", "asa",
    "aps", "oy", "oyj", "ou", "sia", "uab", "kft", "zrt", "nyrt", "doo",
    "sro", "spzoo", "ehf", "hf", "kk",
}
TRADING_AS = re.compile(r"\s+(t/a|trading as|dba|d/b/a)\s+.*$", re.IGNORECASE)


def normalise(name):
    """Return (base tokens, legal form) for a company name."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold().translate(LETTERS).replace("&", " and ")
    text = re.sub(r"['’.]", "", text)          # S.A. -> sa, Sainsbury's
    text = re.sub(r"[\W_]+", " ", text).strip()
    tokens = text.split()
    if tokens[:1] == ["the"]:
        tokens = tokens[1:]
    text = " " + " ".join(tokens) + " "
    for words, short in sorted(FORM_WORDS.items(), key=lambda w: -len(w[0])):
        text = text.replace(" " + words + " ", " " + short + " ")
    tokens = text.split()
    for size in (4, 3, 2, 1):
        tail = " ".join(tokens[-size:])
        if len(tokens) > size and tail in FORMS:
            return tokens[:-size], tail
    return tokens, ""


def compare_names(supplied, registered):
    """Return (verdict, explanation); verdict is matched, unresolved or conflict."""
    if not registered.strip():
        return "unresolved", "the register publishes no name for this record"
    trading = TRADING_AS.search(supplied)
    supplied = TRADING_AS.sub("", supplied)
    s_base, s_form = normalise(supplied)
    r_base, r_form = normalise(registered)
    if s_base == r_base:
        if s_form == r_form:
            return "matched", ("names agree; the trading name after "
                               f"'{trading.group(1)}' was not compared"
                               if trading else "names agree")
        if not s_form:
            return "matched", "names agree; the supplied name leaves out the legal form"
        if not r_form:
            return "matched", "names agree; the register name has no legal form"
        return "unresolved", (f"the legal form differs (supplied '{s_form}', register "
                              f"'{r_form}'); confirm the full legal name, which may "
                              "have changed")
    if not s_form and s_base and r_base[:len(s_base)] == s_base:
        return "unresolved", ("the supplied name is a short or trading form of the "
                              "register name; ask for the full legal name")
    return "conflict", "the register shows a different name for this number"


# --------------------------------------------------------------------------
# Identifiers: always text; compare exactly, or ignoring separators and case.

def compact(value):
    return re.sub(r"[\s./-]", "", value).upper()


def wanted_schemes(text):
    text = text.lower()
    if re.search(r"\blei\b", text):
        return {"lei"}
    if re.search(r"\b(vat|mva|alv|moms|tva|iva|ust)\b", text):
        return {"eu_vat_number", "vat_number"}
    if re.search(r"\b(tin|tax)\b", text):
        return {"tin"}
    return {"national_registry_number"}


def scope_matches(scope, jurisdiction):
    """GB matches GB; CA matches CA and CA-QC; CA-QC matches only CA-QC."""
    if not scope:
        return False
    return scope == jurisdiction or scope.startswith(jurisdiction + "-")


def find_identifier(company, number, schemes, jurisdiction):
    """The identifier entry on this company that is the supplied number."""
    for entry in company.get("identifiers") or []:
        value = entry.get("value") or ""
        if (entry.get("scheme") in schemes
                and scope_matches(entry.get("country_scope"), jurisdiction)
                and compact(value) == compact(number)):
            return entry
    return None


def first_number(company, jurisdiction):
    for entry in company.get("identifiers") or []:
        if (entry.get("scheme") == "national_registry_number"
                and scope_matches(entry.get("country_scope"), jurisdiction)
                and entry.get("status") != "ended"):
            return entry.get("value")
    return None


def record_url(company, number, jurisdiction):
    pattern = REGISTER_URLS.get(jurisdiction.split("-")[0])
    if pattern and number:
        return pattern.format(number=quote(number))
    return COMPANY_PAGE.format(id=company["id"])


def status_text(company):
    status = company.get("company_status")
    if isinstance(status, dict):
        local = status.get("local_name")
        category = status.get("category", "unknown")
        if local and local.casefold() != category.casefold():
            return f"{category}, register status {local}"
        return category
    return status or "status unknown"


def describe(company, number=None):
    parts = [number] if number else []
    parts.append(status_text(company))
    return f"{company.get('name', '(no name)')} ({', '.join(parts)}, {company['id']})"


# --------------------------------------------------------------------------
# Row checks. Each returns (decision, register fields, notes).

def check_by_number(api, row, number, jurisdiction):
    schemes = wanted_schemes(row.get("identifier_scheme", ""))
    scheme_label = "/".join(sorted(schemes))
    if not 3 <= len(" ".join(number.split())) <= 64 or len(compact(number)) < 3:
        return "unresolved", {}, ["The number cannot be searched (it needs 3 to 64 "
                                  "characters); check the source."]
    page = api.search(number, jurisdiction, 10)
    results = page.get("data") or []
    holders = []   # (company, identifier entry)
    others = []
    for result in results[:MAX_PROFILE_READS]:
        company = api.company(result["id"])
        entry = find_identifier(company, number, schemes, jurisdiction)
        if entry and all(c["id"] != company["id"] for c, _ in holders):
            holders.append((company, entry))
        elif not entry:
            others.append(company)
    unread = len(results) - MAX_PROFILE_READS
    lost_zero_hint = ("If the number came from a spreadsheet, check that it kept "
                      "its leading zeros and separators.")

    if not holders:
        if others:
            listed = "; ".join(describe(c, first_number(c, jurisdiction)) for c in others)
            notes = [f"The search for {number} in {jurisdiction} returned other "
                     f"companies, none listing {number} as its {scheme_label}: "
                     f"{listed}."]
        else:
            notes = [f"The search for {number} in {jurisdiction} returned no company."]
        if unread > 0 or page.get("next_cursor"):
            notes.append("More search results were not read.")
        if schemes != {"national_registry_number"}:
            notes.append("Search matches registry numbers (business IDs); in our "
                         "tests it did not find VAT or tax numbers, so ask for the "
                         "registry number.")
        notes.append("This does not prove the number does not exist: check the "
                     "issuing register.")
        if number.strip().isdigit():
            notes.append(lost_zero_hint)
        return "unresolved", {}, notes

    if len(holders) > 1:
        listed = "; ".join(describe(c, e.get("value")) for c, e in holders)
        return "unresolved", {}, [f"{number} is listed on several records: {listed}. "
                                  "Ask which entity the document means."]

    company, entry = holders[0]
    company = api.settle(company)
    value = entry.get("value")
    fields = {
        "register_name": company.get("name", ""),
        "register_number": value,
        "register_record_url": record_url(company, value, jurisdiction),
    }
    state = {"active": "current ", "suspended": "current (suspended) ",
             "ended": "former "}.get(entry.get("status"), "")
    notes = [f"{number} is the {state}{entry.get('country_scope')} "
             f"{entry.get('scheme')} of {describe(company)}."]
    if value != number:
        notes.append(f"The register writes it as {value}.")
    if unread > 0:
        notes.append(f"{unread} more search result(s) were not read.")

    life = (company.get("lifecycle") or {}).get("status", "active")
    if life != "active":
        successors = ", ".join((company.get("lifecycle") or {}).get("successor_ids", []))
        notes.append(f"The record is {life}{': ' + successors if successors else ''}; "
                     "check the register before relying on it.")
        return "unresolved", fields, notes
    if entry.get("status") == "ended":
        ended = f" on {entry['valid_to']}" if entry.get("valid_to") else ""
        notes.append(f"This is a former number: its registration ended{ended}. "
                     "Check which number was in force on the document date.")
        return "unresolved", fields, notes
    if entry.get("status") in (None, "unknown"):
        notes.append("The register states no status for this number.")
    check = company.get("register_check") or {}
    if check.get("outcome") == "not_found":
        notes.append(f"The live check with the register found no record "
                     f"({check.get('checked_at')}); check the register directly.")
        return "unresolved", fields, notes
    if check.get("status") == "completed":
        notes.append(f"Register check: {check.get('outcome')} at {check.get('checked_at')}.")
    elif check.get("status"):
        notes.append(f"Register check: {check['status']}; "
                     f"data observed {company.get('as_of_date', 'on an unknown date')}.")
    if (company.get("company_status") or {}).get("category") == "inactive":
        notes.append("The company is not active in the register.")

    supplied = row.get("supplied_name", "").strip()
    if not supplied:
        notes.append("No supplied name to compare: add the name on the document.")
        return "unresolved", fields, notes
    verdict, why = compare_names(supplied, company.get("name", ""))
    notes.append(f"Supplied name '{supplied}': {why}.")
    if verdict == "conflict":
        notes.extend(named_elsewhere(api, supplied, jurisdiction, company["id"]))
        notes.append("The API returns only the current main name, so check whether "
                     "the register lists the supplied name as a former, parallel or "
                     "auxiliary name; otherwise ask for a corrected document. Do not "
                     "change the number silently.")
    return verdict, fields, notes


def named_elsewhere(api, name, jurisdiction, exclude_id):
    """For a conflict: records whose name equals the supplied name."""
    q = " ".join(name.split())[:64]
    if len(q) < 3:
        return []
    found = []
    for result in api.search(q, jurisdiction, 10).get("data") or []:
        if result["id"] == exclude_id:
            continue
        if compare_names(name, result.get("name", ""))[0] == "matched":
            company = api.company(result["id"])
            found.append(describe(company, first_number(company, jurisdiction)))
        if len(found) == 2:
            break
    if not found:
        return []
    return [f"A record named like the supplied name: {'; '.join(found)}."]


def check_by_name(api, row, jurisdiction):
    name = " ".join(row.get("supplied_name", "").split())
    ask = ("A name alone does not identify a legal entity: ask for the registration "
           "number (and full legal name) on the document.")
    if len(name) < 3:
        return "unresolved", {}, ["The name is too short to search.", ask]
    page = api.search(name[:64], jurisdiction, 25)
    results = page.get("data") or []
    more = bool(page.get("next_cursor"))
    close = []
    for result in results:
        if compare_names(name, result.get("name", ""))[0] == "matched":
            close.append(result)
    notes = []
    if close:
        shown = []
        for result in close[:MAX_CANDIDATES]:
            company = api.company(result["id"])
            shown.append(describe(company, first_number(company, jurisdiction)))
        extra = len(close) - len(shown)
        notes.append(f"{len(close)} record(s) in {jurisdiction} are named "
                     f"'{name}' with or without a legal form: "
                     + "; ".join(shown) + (f"; and {extra} more" if extra else "") + ".")
    elif results:
        names = "; ".join(r.get("name", "?") for r in results[:5])
        count = f"More than {len(results)}" if more else str(len(results))
        notes.append(f"{count} names in {jurisdiction} start with '{name[:64]}'; "
                     f"none of the {len(results)} read is this name with or without "
                     f"a legal form. First in registry name order: {names}"
                     + ("; and more." if more or len(results) > 5 else "."))
    else:
        notes.append(f"No record in {jurisdiction} starts with '{name[:64]}'. This does "
                     "not prove the company does not exist.")
    notes.append(ask)
    return "unresolved", {}, notes


def check_row(api, row):
    jurisdiction = row.get("jurisdiction", "").strip().upper()
    if jurisdiction == "UK":
        jurisdiction = "GB"
    number = row.get("supplied_number", "").strip()
    name = row.get("supplied_name", "").strip()
    if not name and not number:
        return "unresolved", {}, ["The row has no name or number to check."]
    if not re.fullmatch(r"[A-Z]{2}(-[A-Z0-9]{1,3})?", jurisdiction):
        return "unresolved", {}, ["Add the jurisdiction as an ISO code such as GB, FI "
                                  "or CA-QC; the number cannot be checked without it."]
    if number:
        return check_by_number(api, row, number, jurisdiction)
    return check_by_name(api, row, jurisdiction)


# --------------------------------------------------------------------------
# Files: never overwrite the input; append row by row so a run can resume.

def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        sample = handle.read()
    with open(path, "rb") as handle:
        has_bom = handle.read(3) == b"\xef\xbb\xbf"
    reader = csv.DictReader(io.StringIO(sample, newline=""))
    fieldnames = reader.fieldnames or []
    missing = [c for c in COLUMNS if c not in fieldnames]
    if missing:
        sys.exit(f"{path}: missing column(s) {', '.join(missing)}. "
                 f"Expected the worksheet columns: {','.join(COLUMNS)}")
    newline = "\r\n" if "\r\n" in sample else "\n"
    return list(reader), fieldnames, has_bom, newline


def same_source(a, b):
    keys = ("document_ref", "supplied_name", "jurisdiction", "supplied_number")
    return all((a.get(k) or "") == (b.get(k) or "") for k in keys)


def finished_rows(path, rows):
    """Rows of an earlier run of the same input that have a decision."""
    done, _, _, _ = read_csv(path)
    with open(path, "rb") as handle:
        data = handle.read()
    if data and not data.endswith((b"\n", b"\r")):
        done = done[:-1]                # the last row was cut off mid-write
    kept = []
    for old, new in zip(done, rows):
        if not same_source(old, new):
            sys.exit(f"{path} was made from a different input (row "
                     f"{len(kept) + 1} differs). Choose another --output.")
        if old.get("decision") not in ("matched", "unresolved", "conflict"):
            break
        kept.append(old)
    return kept


def write_rows(path, fieldnames, rows, has_bom, newline):
    """Replace path with a header and rows, atomically."""
    temporary = path + ".tmp"
    encoding = "utf-8-sig" if has_bom else "utf-8"
    with open(temporary, "w", newline="", encoding=encoding) as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator=newline)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(temporary, path)


def default_output(path):
    stem, ext = os.path.splitext(path)
    return f"{stem}-checked{ext or '.csv'}"


def plan(rows, start, per_minute):
    requests = 0
    for number, row in enumerate(rows, start=start + 1):
        ref = row.get("document_ref") or f"row {number}"
        juris = row.get("jurisdiction", "").strip().upper()
        if row.get("supplied_number", "").strip():
            what = (f"number lookup: search q={row['supplied_number'].strip()!r} "
                    f"jurisdiction={juris or '?'}, then read up to "
                    f"{MAX_PROFILE_READS} profiles")
            requests += 2
        elif row.get("supplied_name", "").strip():
            what = (f"name only (stays unresolved): search q="
                    f"{row['supplied_name'].strip()!r} jurisdiction={juris or '?'}, "
                    f"then read up to {MAX_CANDIDATES} candidate profiles")
            requests += 2
        else:
            what = "nothing to check"
        print(f"{ref}: {what}")
    minutes = requests / per_minute
    print(f"\n{len(rows)} row(s); about {requests} requests or more "
          f"(at least {minutes:.1f} min at {per_minute}/min). No request was sent.")


def main(argv=None):
    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__.rsplit("\n\n", 1)[0],
        epilog="example:\n  python3 bulk_match.py --dry-run suppliers.csv\n"
        "  python3 bulk_match.py suppliers.csv -o suppliers-checked.csv\n"
        "  python3 bulk_match.py suppliers.csv -o suppliers-checked.csv --resume\n\n"
        "Data from CompanyRegistryAPI.com, Powered by Coragrid. A 'matched' row is a\n"
        "pre-check: keep the issuing register's own record as your evidence.")
    parser.add_argument("input", help="worksheet CSV (read only)")
    parser.add_argument("-o", "--output",
                        help="where to write the checked copy "
                        "(default: INPUT-checked.csv next to the input)")
    parser.add_argument("--resume", action="store_true",
                        help="continue an interrupted run, keeping rows already in OUTPUT")
    parser.add_argument("--force", action="store_true",
                        help="replace OUTPUT if it exists")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the requests each row would make, send none")
    parser.add_argument("--rows", type=int, metavar="N",
                        help="check only the first N rows (try a sample first)")
    parser.add_argument("--only-empty", action="store_true",
                        help="copy rows that already have a decision unchanged")
    parser.add_argument("--per-minute", type=int, default=50, metavar="N",
                        help="requests per minute, 1 to 60 (default 50; the API "
                        "allows 60 per client address)")
    parser.add_argument("-q", "--quiet", action="store_true", help="no progress lines")
    args = parser.parse_args(argv)

    if not 1 <= args.per_minute <= 60:
        parser.error("--per-minute must be between 1 and 60")
    output = args.output or default_output(args.input)
    if not os.path.isdir(os.path.dirname(os.path.abspath(output))):
        parser.error(f"the folder for {output} does not exist")
    if os.path.exists(output) and os.path.samefile(output, args.input):
        parser.error("the output must be a different file from the input")
    rows, fieldnames, has_bom, newline = read_csv(args.input)
    if args.rows is not None:
        rows = rows[:max(0, args.rows)]

    kept = []
    if os.path.exists(output) and not args.dry_run:
        if args.resume:
            kept = finished_rows(output, rows)
        elif not args.force:
            parser.error(f"{output} exists: pass --resume to continue it "
                         "or --force to replace it")
    if args.dry_run:
        plan(rows, 0, args.per_minute)
        return 0

    def log(message):
        if not args.quiet:
            print(message, file=sys.stderr)

    api = Api(args.per_minute, log)
    today = datetime.date.today().isoformat()
    counts = {"matched": 0, "unresolved": 0, "conflict": 0, "copied": 0}
    write_rows(output, fieldnames, kept, has_bom, newline)
    if kept:
        log(f"Resuming after {len(kept)} finished row(s).")
    written, ref = len(kept), ""
    try:
        with open(output, "a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames,
                                    lineterminator=newline)
            for number, row in enumerate(rows[written:], start=written + 1):
                ref = row.get("document_ref") or f"row {number}"
                previous = (row.get("decision") or "").strip()
                if args.only_empty and previous:
                    decision, out = "copied", row
                else:
                    try:
                        decision, fields, notes = check_row(api, row)
                    except ApiError as error:
                        if error.status != 400:
                            raise
                        decision, fields = "unresolved", {}
                        notes = [f"The API refused this lookup: {error}."]
                    out = dict(row, **{column: "" for column in FILLED})
                    out.update(fields)
                    notes.append("Source: CompanyRegistryAPI.com, Powered by Coragrid.")
                    if previous and previous != decision:
                        notes.append(f"The input said {previous}.")
                    if (row.get("notes") or "").strip():
                        notes.append(f"Earlier notes: {row['notes'].strip()}")
                    out.update(checked_on=today, decision=decision, notes=" ".join(notes))
                writer.writerow(out)
                handle.flush()
                written += 1
                counts[decision] += 1
                log(f"[{number}/{len(rows)}] {ref}: {decision} "
                    f"({api.count} requests so far)")
    except (ApiError, KeyboardInterrupt) as error:
        reason = error if isinstance(error, ApiError) else "interrupted"
        sys.exit(f"Stopped at {ref}: {reason}\n{written} of {len(rows)} row(s) are "
                 f"in {output}; run again with --resume to continue.")
    summary = ", ".join(f"{n} {d}" for d, n in counts.items() if n)
    log(f"Wrote {output}: {summary}; {api.count} requests. Powered by Coragrid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
