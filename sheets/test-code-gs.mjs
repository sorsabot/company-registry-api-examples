#!/usr/bin/env node
// Runs Code.gs outside Google Sheets against the live API, with small shims
// for the Apps Script services it uses. This checks the functions' logic and
// the API calls; it does not prove how Google Sheets displays the results.
//
//   node test-code-gs.mjs
//
// About 7 live requests. Node.js 18 or later, no dependencies.

import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import vm from "node:vm";

// --- Shims ---------------------------------------------------------------

let liveRequests = 0;
const fakeAnswers = []; // queued synthetic responses, used before live ones

// UrlFetchApp.fetch is synchronous in Apps Script; run Node's fetch in a
// child process to get the same blocking behaviour.
function fetchSync(url, headers) {
  const script = `
    const r = await fetch(process.argv[1], { headers: JSON.parse(process.argv[2]) });
    const body = await r.text();
    process.stdout.write(JSON.stringify({ status: r.status, headers: Object.fromEntries(r.headers), body }));`;
  const out = execFileSync(process.execPath, ["--input-type=module", "-e", script, url, JSON.stringify(headers)], {
    encoding: "utf8",
  });
  return JSON.parse(out);
}

// Header-Name-Casing, since Apps Script's casing is not documented.
const titleCase = (name) => name.replace(/(^|-)([a-z])/g, (_, dash, c) => dash + c.toUpperCase());

const UrlFetchApp = {
  fetch(url, options = {}) {
    if (!options.muteHttpExceptions) throw new Error("test: Code.gs must set muteHttpExceptions");
    const answer = fakeAnswers.shift() ?? (liveRequests++, fetchSync(url, options.headers ?? {}));
    const headers = Object.fromEntries(Object.entries(answer.headers).map(([k, v]) => [titleCase(k), v]));
    return {
      getResponseCode: () => answer.status,
      getContentText: () => answer.body,
      getAllHeaders: () => headers,
      getHeaders: () => headers,
    };
  },
};

// CacheService with the documented limits: 250-character keys, 100 KB values,
// at most 21600 seconds.
const store = new Map();
const CacheService = {
  getScriptCache: () => ({
    get(key) {
      const entry = store.get(key);
      return entry && entry.expires > Date.now() ? entry.value : null;
    },
    put(key, value, seconds = 600) {
      if (key.length > 250) throw new Error("test: cache key longer than 250 characters");
      if (Buffer.byteLength(value) > 100 * 1024) throw new Error("Argument too large: value");
      if (seconds > 21600) throw new Error("test: expiration above 21600 seconds");
      store.set(key, { value, expires: Date.now() + seconds * 1000 });
    },
  }),
};

const Utilities = {
  DigestAlgorithm: { SHA_256: "sha256" },
  computeDigest: (algorithm, text) => [...createHash(algorithm).update(text, "utf8").digest()].map((b) => (b > 127 ? b - 256 : b)),
  base64EncodeWebSafe: (bytes) => Buffer.from(bytes.map((b) => b & 255)).toString("base64url"),
  sleep: (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms),
};

const sheet = vm.createContext({ UrlFetchApp, CacheService, Utilities });
vm.runInContext(readFileSync(new URL("./Code.gs", import.meta.url), "utf8"), sheet, { filename: "Code.gs" });

// --- Checks --------------------------------------------------------------

let failures = 0;
function check(label, formula, expect) {
  const before = liveRequests;
  let result;
  let error;
  try {
    result = formula();
  } catch (thrown) {
    error = thrown.message;
  }
  const shown = error ? `#ERROR! ${error}` : JSON.stringify(result);
  const problem = expect({ result, error });
  console.log(`${problem ? "FAIL" : "ok  "} ${label}  [${liveRequests - before} live request(s)]`);
  console.log(`     -> ${shown}`);
  if (problem) {
    console.log(`     ${problem}`);
    failures++;
  }
}
const fail = (condition, message) => (condition ? null : message);

check('=COMPANY_SEARCH("TESCO STORES", "GB", 5)', () => sheet.COMPANY_SEARCH("TESCO STORES", "GB", 5), ({ result }) =>
  fail(result?.[0]?.[0] === "Company ID" &&
    result.filter((row) => row[1] === "TESCO STORES LIMITED").length === 2 &&
    result.at(-1)[0] === "Powered by Coragrid", "expected a header, two TESCO STORES LIMITED rows and the attribution"));

check("same formula again (recalculation)", () => sheet.COMPANY_SEARCH("TESCO STORES", "GB", 5), ({ result }) =>
  fail(result?.length > 2, "expected the cached table"));

let tescoStores;
check('=COMPANY_ID_BY_NUMBER("00519500", "GB")', () => (tescoStores = sheet.COMPANY_ID_BY_NUMBER("00519500", "GB")), ({ result }) =>
  fail(/^co_[0-9a-z]{26}$/.test(result ?? ""), "expected one company ID"));

check('=COMPANY_FIELD(<that ID>, "registry_number")', () => sheet.COMPANY_FIELD(tescoStores, "registry_number"), ({ result }) =>
  fail(result === "00519500", "expected the text 00519500 with its leading zeros"));

check('=COMPANY_FIELD(<that ID>, "name")', () => sheet.COMPANY_FIELD(tescoStores, "name"), ({ result }) =>
  fail(result === "TESCO STORES LIMITED", "expected TESCO STORES LIMITED"));

check("=COMPANY_ID_BY_NUMBER(519500, \"GB\")  (a number cell)", () => sheet.COMPANY_ID_BY_NUMBER(519500, "GB"), ({ error }) =>
  fail(/leading zeros/.test(error ?? ""), "expected a leading-zeros error"));

check('=COMPANY_SEARCH("ab")', () => sheet.COMPANY_SEARCH("ab"), ({ error }) =>
  fail(/3 to 64/.test(error ?? ""), "expected a length error"));

check('=COMPANY_FIELD(<that ID>, "colour")', () => sheet.COMPANY_FIELD(tescoStores, "colour"), ({ error }) =>
  fail(/unknown field/.test(error ?? ""), "expected an unknown-field error"));

check('=COMPANY_FIELD("co_00000000000000000000000009", "name")', () => sheet.COMPANY_FIELD("co_00000000000000000000000009", "name"), ({ error }) =>
  fail(/404 not_found/.test(error ?? ""), "expected the API's 404 problem"));

let marimekko;
check('=COMPANY_ID_BY_NUMBER("0111316-2", "FI")', () => (marimekko = sheet.COMPANY_ID_BY_NUMBER("0111316-2", "FI")), ({ result }) =>
  fail(/^co_[0-9a-z]{26}$/.test(result ?? ""), "expected one company ID"));

check('=COMPANY_FIELD(<that ID>, "legal_form")', () => sheet.COMPANY_FIELD(marimekko, "legal_form"), ({ result }) =>
  fail(result === "Julkinen osakeyhtiö", "expected Julkinen osakeyhtiö"));

const problem429 = (seconds) => ({
  status: 429,
  headers: { "retry-after": String(seconds), "content-type": "application/problem+json" },
  body: JSON.stringify({ status: 429, code: "rate_limited", detail: `The free API allows a bounded number of requests per minute per client; retry after ${seconds} seconds.` }),
});

fakeAnswers.push(problem429(1));
check('=COMPANY_SEARCH("Marimekko", "FI")  after a synthetic 429, Retry-After: 1', () => sheet.COMPANY_SEARCH("Marimekko", "FI"), ({ result }) =>
  fail(result?.some((row) => row[1] === "Marimekko Oyj"), "expected a retry and then the live answer"));

fakeAnswers.push(problem429(30));
check('=COMPANY_SEARCH("Marimekko Services", "FI")  after a synthetic 429, Retry-After: 30', () => sheet.COMPANY_SEARCH("Marimekko Services", "FI"), ({ error }) =>
  fail(/429 rate_limited/.test(error ?? "") && /retry after 30 seconds/.test(error), "expected a readable 429 error without waiting 30 s"));

console.log(`\n${failures ? `${failures} check(s) failed` : "All checks passed"}; ${liveRequests} live request(s).`);
process.exitCode = failures ? 1 : 0;
