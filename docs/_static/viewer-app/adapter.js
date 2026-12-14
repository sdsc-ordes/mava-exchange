// Load-time adapter: turns a format 0.3 manifest.jsonld (nested, compacted
// JSON-LD) into the 0.2-like in-memory shape viewer.js renders
// ({version, tracks: {name: def}, videos: [{id, files, width, height}]}).
// Read as plain JSON; no JSON-LD processing. Also usable from Node.
;(function () {
  const after = (iri, prefix) =>
    iri && iri.startsWith(prefix)
      ? decodeURIComponent(iri.slice(prefix.length))
      : iri

  function trackFromSeries(s, videoIri) {
    const name = (iri) => after(iri, videoIri + "/")
    const dims = (s.columns || []).filter((c) => c.type === "Dimension")
    const def = {
      type: "mava:" + s.type,
      description: s.description || "",
      columns: (s.columns || []).map((c) => c.name),
    }
    if (dims.length) {
      def.dimensions = {}
      for (const c of dims) {
        def.dimensions[c.name] = { description: c.description || "" }
        if (c.range) def.dimensions[c.name].range = c.range
      }
    }
    if (s.samplingInterval != null)
      def.sampling_interval_seconds = s.samplingInterval
    if (s.parent) def.parent = name(s.parent)
    if (s.derivedFrom && s.derivedFrom.length)
      def.derived_from = s.derivedFrom.map(name)
    if (s.method) def.method = s.method
    if (s.tools && s.tools.length) {
      def.tool_data_model = {}
      for (const t of s.tools) def.tool_data_model[t.tool] = t.metadata || {}
    }
    return def
  }

  function adaptManifest(m) {
    const tracks = {}
    const videos = (m.videos || []).map((v) => {
      const video = { id: after(v.id, m.id + "#"), src: v.src, files: {} }
      if (v.title) video.title = v.title
      if (v.frameWidth != null) video.width = v.frameWidth
      if (v.frameHeight != null) video.height = v.frameHeight
      if (v.fps != null) video.fps = v.fps
      if (v.durationSeconds != null) video.duration_seconds = v.durationSeconds
      for (const s of v.series || []) {
        video.files[s.name] = s.file
        // 0.2 has one definition per track name; the first video's wins.
        if (!tracks[s.name]) tracks[s.name] = trackFromSeries(s, v.id)
      }
      return video
    })
    return {
      version: m.formatVersion,
      created: m.created,
      description: m.description || "",
      package_id: m.id,
      tracks,
      videos,
    }
  }

  // Pick and parse the manifest from the zip's file names.
  async function loadManifest(zip) {
    const ld = zip.file("manifest.jsonld")
    if (ld) return adaptManifest(JSON.parse(await ld.async("text")))
    const old = zip.file("manifest.json")
    if (old) return JSON.parse(await old.async("text"))
    throw new Error("manifest.jsonld / manifest.json not found in package")
  }

  const api = { adaptManifest, loadManifest }
  if (typeof module !== "undefined") module.exports = api
  else globalThis.MediaPkgAdapter = api
})()
