// Fetch a fixed snapshot of two public bibliographic APIs for the demo task.
// Usage: node fetch_snapshot.mjs <out-dir>
// Crossref and OpenAlex are queried once; the raw responses are saved verbatim
// so the task can be re-run offline and reviewed later.

import fs from "node:fs";
import path from "node:path";

const outDir = process.argv[2];
if (!outDir) {
  console.error("usage: node fetch_snapshot.mjs <out-dir>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });

const QUERY = "perovskite solar cell passivation stability";
const UA = "litsearch-demo/1.0 (mailto:demo@example.org)";

const crossrefUrl =
  "https://api.crossref.org/works?query.bibliographic=" + encodeURIComponent(QUERY) +
  "&rows=50&filter=type:journal-article" +
  "&select=DOI,title,author,issued,container-title,abstract,type,is-referenced-by-count,URL,volume,page";

const openalexUrl =
  "https://api.openalex.org/works?search=" + encodeURIComponent(QUERY) +
  "&per-page=50&mailto=demo@example.org" +
  "&select=id,doi,display_name,publication_year,authorships,primary_location,abstract_inverted_index,cited_by_count,type";

async function get(url, headers) {
  const res = await fetch(url, { headers });
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  return await res.text();
}

const crText = await get(crossrefUrl, { "User-Agent": UA });
fs.writeFileSync(path.join(outDir, "crossref_items.json"), crText, "utf8");

const oaText = await get(openalexUrl, { "User-Agent": UA });
fs.writeFileSync(path.join(outDir, "openalex_page.json"), oaText, "utf8");

const cr = JSON.parse(crText);
const oa = JSON.parse(oaText);
console.log("crossref items:", cr.message.items.length);
console.log("openalex results:", oa.results.length);

const crDois = new Set(cr.message.items.map((i) => (i.DOI || "").toLowerCase()));
const oaDois = oa.results.map((w) => (w.doi || "").replace("https://doi.org/", "").toLowerCase());
const overlap = oaDois.filter((d) => d && crDois.has(d)).length;
console.log("openalex records whose DOI also appears in crossref:", overlap);
