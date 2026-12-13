// node tmp_spike/compare_adapter.js <ro-crate-metadata.json> <0.2 manifest.json>
// Deep-compares the adapted 0.3 crate with a 0.2 manifest (tracks + videos).
const fs = require("fs")
const { crateToManifest } = require("../docs/_static/viewer-app/adapter.js")
const a = crateToManifest(JSON.parse(fs.readFileSync(process.argv[2], "utf8")))
const b = JSON.parse(fs.readFileSync(process.argv[3], "utf8"))
const norm = (x) =>
  JSON.stringify(x, (k, v) =>
    v && typeof v === "object" && !Array.isArray(v)
      ? Object.fromEntries(
          Object.entries(v).sort(([p], [q]) => (p < q ? -1 : 1)),
        )
      : v,
  )
let diffs = 0
for (const name of new Set([
  ...Object.keys(a.tracks),
  ...Object.keys(b.tracks),
]))
  if (norm(a.tracks[name]) !== norm(b.tracks[name])) {
    diffs++
    console.log(
      "track",
      name,
      "\n  0.3:",
      norm(a.tracks[name]),
      "\n  0.2:",
      norm(b.tracks[name]),
    )
  }
b.videos.forEach((v, i) => {
  if (norm(a.videos[i]) !== norm(v)) {
    diffs++
    console.log(
      "video",
      v.id,
      "\n  0.3:",
      norm(a.videos[i]),
      "\n  0.2:",
      norm(v),
    )
  }
})
console.log("differences:", diffs)
