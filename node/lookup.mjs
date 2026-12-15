#!/usr/bin/env node
// Search for a company, read its profile and its current officers with the
// free CompanyRegistryAPI.com API. Data: Powered by Coragrid.
//
//   node lookup.mjs "TESCO PLC" GB      search by name in a jurisdiction
//   node lookup.mjs 0111316-2 FI        search by registry number
//   node lookup.mjs co_1pv6xyae6yzr9ff3sdy89x33g2   read a known company ID
//
// Node.js 18 or later (built-in fetch). No dependencies, no API key.

const BASE = process.env.COMPANY_REGISTRY_API_BASE ?? "https://api.companyregistryapi.com";

// An RFC 9457 problem document returned by the API, such as
// {"status":404,"code":"not_found","detail":"...","request_id":"req_..."}.
class ApiProblem extends Error {
  constructor(status, problem) {
    super(`${status} ${problem.code ?? ""}: ${problem.detail ?? "no detail"}`);
    this.status = status;
    this.problem = problem;
  }
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function get(path, params = {}, attempt = 1) {
  const url = new URL(path, BASE);
  for (const [key, value] of Object.entries(params)) {
    if (value) url.searchParams.set(key, value);
  }
  const response = await fetch(url, { headers: { accept: "application/json" } });
  if (response.ok) return response.json();

  const problem = await response.json().catch(() => ({}));
  // 429 rate_limited and 503 upstream_busy say how long to wait.
  const wait = Number(response.headers.get("retry-after"));
  if ([429, 503].includes(response.status) && attempt < 3 && wait > 0 && wait <= 60) {
    console.error(`${response.status} ${problem.code}: retrying in ${wait} s`);
    await sleep(wait * 1000);
    return get(path, params, attempt + 1);
  }
  throw new ApiProblem(response.status, problem);
}

function statusOf(company) {
  const status = company.company_status;
  if (typeof status === "string") return status; // older shape, still valid
  if (!status) return "unknown";
  const local = status.local_name;
  if (!local || local.toLowerCase() === status.category) return status.category;
  return `${status.category} (register: ${local})`;
}

async function main() {
  const [query = "TESCO PLC", jurisdiction] = process.argv.slice(2);
  let id = query;

  if (!/^co_[0-9a-z]{26}$/.test(query)) {
    const page = await get("/v1/search", { q: query, jurisdiction, limit: 5 });
    console.log(`Search "${query}"${jurisdiction ? ` in ${jurisdiction}` : ""}:`);
    if (page.data.length === 0) {
      console.log("  No company matches. That does not prove none exists.");
      return;
    }
    for (const company of page.data) {
      console.log(`  ${company.id}  ${company.name ?? "(no name)"}  ${statusOf(company)}`);
    }
    if (page.next_cursor) console.log("  ... more results on the next page");
    // Results are in registry name order with no relevance score:
    // check that the first one is the company you mean.
    id = page.data[0].id;
  }

  const { data: company } = await get(`/v1/companies/${id}`);
  console.log(`\nCompany ${company.id}`);
  console.log(`  Name:        ${company.name ?? "(not published)"}`);
  console.log(`  Status:      ${statusOf(company)}; record ${company.lifecycle.status}`);
  console.log(`  Legal form:  ${company.legal_form ?? "(not published)"}`);
  for (const entry of company.identifiers ?? []) {
    const scope = entry.country_scope ? ` ${entry.country_scope}` : "";
    console.log(`  Identifier:  ${entry.value} (${entry.scheme}${scope}, ${entry.status ?? "status not stated"})`);
  }
  const check = company.register_check;
  if (check) console.log(`  Register check: ${check.status}${check.outcome ? `, ${check.outcome}` : ""}${check.checked_at ? ` at ${check.checked_at}` : ""}`);
  if (company.lifecycle.status !== "active") {
    console.log("  This record is not current: see lifecycle.canonical_id or successor_ids.");
  }

  const officers = await get(`/v1/companies/${company.id}/officers`);
  console.log(`\nCurrent officers (${officers.data.length}${officers.has_more ? "+" : ""}):`);
  if (officers.data.length === 0) console.log("  None returned; not every register publishes officers.");
  for (const officer of officers.data) {
    const roles = (officer.roles ?? []).join(", ") || "role not stated";
    const since = officer.appointed_on ? ` since ${officer.appointed_on}` : "";
    console.log(`  ${officer.name}  ${roles}${since}  [${officer.source.system}]`);
  }
  console.log(`\n${officers.attribution}`);
}

main().catch((error) => {
  if (error instanceof ApiProblem) {
    const requestId = error.problem.request_id ? ` (request ${error.problem.request_id})` : "";
    console.error(`Error ${error.message}${requestId}`);
  } else {
    console.error(`Error: ${error.message}`);
  }
  process.exitCode = 1;
});
