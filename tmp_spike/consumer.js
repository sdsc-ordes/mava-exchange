// Plain-JSON consumer of a MAVA RO-Crate: node consumer.js <dir>/ro-crate-metadata.json
const g = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"))["@graph"];
const byId = Object.fromEntries(g.map((e) => [e["@id"], e]));
const list = (v) => (v === undefined ? [] : Array.isArray(v) ? v : [v]);
const root = byId["./"];
for (const v of list(root.about).map((r) => byId[r["@id"]])) {
  console.log(`${v["@id"]}  ${v.name ?? ""}`);
  for (const s of list(root.hasPart).map((r) => byId[r["@id"]])) {
    if (s.about?.["@id"] !== v["@id"]) continue;
    const cols = list(s.variableMeasured).map((r) => byId[r["@id"]]);
    cols.sort((a, b) => a.position - b.position);
    console.log(`  ${s.name.padEnd(22)} ${cols.map((c) => c.name).join(", ")}`);
  }
}
