// Plain-JSON consumer of manifest.jsonld: no JSON-LD library, no dependencies.
// Usage: node consumer.js path/to/manifest.jsonld
const fs = require("fs");
const m = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
console.log(`package ${m.id} (format ${m.formatVersion})`);
for (const video of m.videos) {
  const videoId = decodeURIComponent(video.id.slice(m.id.length + 1));
  console.log(`video ${videoId}: ${video.src}`);
  for (const s of video.series) {
    const cols = s.columns.map((c) => c.name + (c.type === "Dimension" ? "*" : ""));
    console.log(`  ${s.name.padEnd(22)} ${s.type.padEnd(18)} ${cols.join(", ")}`);
  }
}
