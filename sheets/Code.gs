/**
 * Company registry lookups for Google Sheets, using the free
 * CompanyRegistryAPI.com API (no key). Data: Powered by Coragrid; show that
 * attribution wherever you display the data.
 *
 *   =COMPANY_SEARCH("TESCO STORES", "GB", 5)       candidates as a table
 *   =COMPANY_ID_BY_NUMBER("00519500", "GB")        the company holding a number
 *   =COMPANY_FIELD(B2, "registry_number")          one value from a profile
 *
 * Answers are cached for six hours so recalculation does not spend the
 * API's rate limit (60 requests a minute per client address).
 */

const API_BASE = "https://api.companyregistryapi.com";
const CACHE_SECONDS = 6 * 60 * 60; // the CacheService maximum

/**
 * Lists companies whose name or registry number starts with the query, in
 * registry name order (no relevance score). A name alone does not identify a
 * legal entity: confirm the registry number before relying on a row.
 *
 * @param {string} query The start of a company name or registry number, 3 to 64 characters.
 * @param {string} jurisdiction Optional registration jurisdiction, such as "GB", "FI" or "CA-QC".
 * @param {number} limit Optional number of results, 1 to 25 (default 10).
 * @return A table of company ID, name, status and address country.
 * @customfunction
 */
function COMPANY_SEARCH(query, jurisdiction, limit) {
  const q = String(query == null ? "" : query).replace(/\s+/g, " ").trim();
  if (q.length < 3 || q.length > 64) {
    throw new Error("COMPANY_SEARCH: the query must be 3 to 64 characters.");
  }
  const params = { q: q, limit: limit ? Math.max(1, Math.min(25, Math.floor(limit))) : 10 };
  if (jurisdiction) params.jurisdiction = String(jurisdiction).trim().toUpperCase();

  const page = apiGet_("/v1/search", params);
  const rows = [["Company ID", "Name", "Status", "Address country"]];
  page.data.forEach(function (company) {
    rows.push([company.id, company.name || "", statusOf_(company), company.country_code || ""]);
  });
  if (page.data.length === 0) rows.push(["No company matches", "", "", ""]);
  if (page.next_cursor) rows.push(["More results exist: narrow the query", "", "", ""]);
  rows.push(["Powered by Coragrid", "", "", ""]);
  return rows;
}

/**
 * Returns the company ID whose current registry number in the jurisdiction
 * is the given number. Format the number's cell as plain text so leading
 * zeros survive.
 *
 * @param {string} number The registry number as text, such as "00519500".
 * @param {string} jurisdiction The registration jurisdiction, such as "GB".
 * @return The company ID (co_...), or a sentence saying why there is none.
 * @customfunction
 */
function COMPANY_ID_BY_NUMBER(number, jurisdiction) {
  if (typeof number === "number") {
    throw new Error("COMPANY_ID_BY_NUMBER: the number arrived as a number, so leading " +
      "zeros may be lost. Format the cell as plain text and type the number again.");
  }
  const value = String(number == null ? "" : number).trim();
  const scope = String(jurisdiction == null ? "" : jurisdiction).trim().toUpperCase();
  if (value.length < 3 || !/^[A-Z]{2}(-[A-Z0-9]{1,3})?$/.test(scope)) {
    throw new Error("COMPANY_ID_BY_NUMBER: give a number and a jurisdiction such as \"GB\".");
  }

  // Search results carry no identifiers: read each candidate's profile.
  const page = apiGet_("/v1/search", { q: value, jurisdiction: scope, limit: 5 });
  const found = [];
  page.data.forEach(function (result) {
    const company = apiGet_("/v1/companies/" + encodeURIComponent(result.id), {}).data;
    (company.identifiers || []).forEach(function (entry) {
      const inScope = entry.country_scope === scope ||
        String(entry.country_scope || "").indexOf(scope + "-") === 0;
      if (entry.scheme === "national_registry_number" && inScope &&
          entry.status !== "ended" && compact_(entry.value) === compact_(value) &&
          found.indexOf(company.id) < 0) {
        found.push(company.id);
      }
    });
  });
  if (found.length === 1) return found[0];
  if (found.length > 1) return "Several records hold " + value + ": " + found.join(", ");
  return "No current record in " + scope + " lists " + value +
    " (that does not prove none exists; check the register)";
}

/**
 * Returns one value from a company profile, as text.
 *
 * @param {string} companyId A company ID (co_...) from COMPANY_SEARCH or COMPANY_ID_BY_NUMBER.
 * @param {string} field One of: name, status, register_status, legal_form, registry_number,
 *     jurisdiction, vat_number, lei, country_code, as_of_date, lifecycle, register_check, activity.
 * @return The value, or an empty cell when the register does not publish it.
 * @customfunction
 */
function COMPANY_FIELD(companyId, field) {
  const id = String(companyId == null ? "" : companyId).trim();
  if (!/^co_[0-9a-z]{26}$/.test(id)) {
    throw new Error("COMPANY_FIELD: \"" + id + "\" is not a company ID (co_ and 26 characters).");
  }
  const read = FIELDS_[String(field || "").trim().toLowerCase()];
  if (!read) {
    throw new Error("COMPANY_FIELD: unknown field. Use one of: " + Object.keys(FIELDS_).join(", "));
  }
  const value = read(apiGet_("/v1/companies/" + encodeURIComponent(id), {}).data);
  return value == null ? "" : String(value);
}

const FIELDS_ = {
  name: function (c) { return c.name; },
  status: function (c) { return statusOf_(c); },
  register_status: function (c) { return c.company_status && c.company_status.local_name; },
  legal_form: function (c) { return c.legal_form; },
  registry_number: function (c) { return valueOf_(c, ["national_registry_number"]); },
  jurisdiction: function (c) {
    const scoped = (c.identifiers || []).filter(function (e) { return e.country_scope; })[0];
    return scoped && scoped.country_scope;
  },
  vat_number: function (c) { return valueOf_(c, ["eu_vat_number", "vat_number"]); },
  lei: function (c) { return valueOf_(c, ["lei"]); },
  country_code: function (c) { return c.country_code; },
  as_of_date: function (c) { return c.as_of_date; },
  lifecycle: function (c) { return c.lifecycle && c.lifecycle.status; },
  register_check: function (c) {
    const check = c.register_check;
    return check && [check.status, check.outcome, check.checked_at].filter(Boolean).join(" ");
  },
  activity: function (c) {
    const code = (c.classifications || [])[0];
    return code && code.scheme + " " + code.code + (code.label ? " " + code.label : "");
  },
};

// The first current identifier of one of the schemes, as text.
function valueOf_(company, schemes) {
  const entry = (company.identifiers || []).filter(function (e) {
    return schemes.indexOf(e.scheme) >= 0 && e.status !== "ended";
  })[0];
  return entry && entry.value;
}

function statusOf_(company) {
  const status = company.company_status;
  if (!status) return "";
  if (typeof status === "string") return status; // the older shape, still valid
  const local = status.local_name;
  if (!local || local.toLowerCase() === status.category) return status.category;
  return status.category + " (" + local + ")";
}

function compact_(value) {
  return String(value || "").replace(/[\s.\/-]/g, "").toUpperCase();
}

// GET a path, from the cache when possible. Waits once on 429 or 503 when
// Retry-After is short; otherwise throws the API's problem as a readable error.
function apiGet_(path, params) {
  const url = API_BASE + path + queryString_(params);
  const cache = CacheService.getScriptCache();
  const key = "crapi:" + Utilities.base64EncodeWebSafe(
    Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, url));
  const hit = cache.get(key);
  if (hit) return JSON.parse(hit);

  for (let attempt = 1; ; attempt++) {
    const response = UrlFetchApp.fetch(url, {
      muteHttpExceptions: true,
      headers: { Accept: "application/json" },
    });
    const code = response.getResponseCode();
    const text = response.getContentText();
    if (code === 200) {
      try {
        cache.put(key, text, CACHE_SECONDS);
      } catch (error) {
        // Larger than the 100 KB a cache entry holds: use it uncached.
      }
      return JSON.parse(text);
    }
    const wait = Number(header_(response, "Retry-After"));
    if ((code === 429 || code === 503) && attempt === 1 && wait > 0 && wait <= 10) {
      Utilities.sleep(wait * 1000);
      continue;
    }
    throw new Error(problemMessage_(code, text));
  }
}

// An RFC 9457 problem document as one sentence.
function problemMessage_(status, text) {
  let problem = {};
  try {
    problem = JSON.parse(text) || {};
  } catch (error) {
    // Not JSON: keep the status alone.
  }
  let message = "CompanyRegistryAPI " + status + (problem.code ? " " + problem.code : "") +
    ": " + (problem.detail || "the request failed");
  if (status === 429) {
    message += " (Many cells looking up at once can pass the free limit of 60 requests " +
      "a minute; recalculate later.)";
  }
  return message;
}

function queryString_(params) {
  const parts = Object.keys(params || {}).map(function (name) {
    return encodeURIComponent(name) + "=" + encodeURIComponent(params[name]);
  });
  return parts.length ? "?" + parts.join("&") : "";
}

// Header names' case is not documented for UrlFetchApp, so compare without it.
function header_(response, name) {
  const headers = response.getAllHeaders();
  for (const key in headers) {
    if (key.toLowerCase() === name.toLowerCase()) {
      return Array.isArray(headers[key]) ? headers[key][0] : headers[key];
    }
  }
  return null;
}
