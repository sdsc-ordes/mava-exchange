// node tmp_spike/check_adapter.js <ro-crate-metadata.json | manifest.json> ...
// Feeds each file through the viewer adapter (format chosen by file name).
const fs = require("fs")
const path = require("path")
const { FORMATS } = require("../docs/_static/viewer-app/adapter.js")

for (const file of process.argv.slice(2)) {
  const fmt = FORMATS.find((f) => f.fileName === path.basename(file))
  const m = fmt.toManifest(JSON.parse(fs.readFileSync(file, "utf8")))
  console.log(
    `== ${fmt.fileName}: version ${m.version}, ${m.videos.length} videos, ${Object.keys(m.tracks).length} track names`,
  )
  for (const v of m.videos) {
    console.log(
      `${v.id}  ${v.width}x${v.height} @${v.fps}fps ${v.duration_seconds}s`,
    )
    for (const [name, p] of Object.entries(v.files)) {
      const t = m.tracks[name]
      const dims = Object.entries(t.dimensions || {}).map(
        ([d, x]) => `${d}${x.range || ""}`,
      )
      const rel = [
        t.parent && `parent=${t.parent}`,
        t.derived_from && `from=${t.derived_from.join("+")}/${t.method}`,
        t.tool_data_model && `tdm=${JSON.stringify(t.tool_data_model)}`,
      ].filter(Boolean)
      console.log(
        `  ${name.padEnd(21)} ${t.type.slice(5).padEnd(20)} [${t.columns.join(",")}] ` +
          `${dims.length ? "dims=" + dims.join(",") : ""} ${rel.join(" ")}  (${p})`,
      )
    }
  }
}
