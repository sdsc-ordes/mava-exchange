/**
 * Load-time adapter: turn RO-Crate metadata (format 0.3, ro-crate-metadata.json)
 * into the 0.2 manifest shape the rest of viewer.js uses. A 0.2 manifest.json
 * passes through unchanged. Mirrors CrateIndex in src/mava_exchange/reader.py.
 * Classic script (global `mavaAdapter`) and CommonJS module (Node checks).
 */
;(function () {
  const SERIES_TYPES = [
    "AnnotationSeries",
    "AnnotationListSeries",
    "ObservationSeries",
    "RegionSeries",
  ]
  const asList = (v) => (v == null ? [] : Array.isArray(v) ? v : [v])
  const refId = (v) => (v && typeof v === "object" ? v["@id"] : v)
  const typesOf = (e) => asList(e && e["@type"])
  const seriesType = (e) => typesOf(e).find((t) => SERIES_TYPES.includes(t))
  const fmt = (n) => String(Number(n)) // 0.0 -> "0", like Python's :g for these
  // Order is carried by `position`, never by JSON array order (RDF does not
  // keep it). Missing or malformed positions sort last, then by @id.
  const pos = (e) => (Number.isInteger(e && e.position) ? e.position : Infinity)
  const byPosition = (a, b) =>
    pos(a) - pos(b) || (a["@id"] || "").localeCompare(b["@id"] || "") || 0

  function rangeStr(col) {
    const lo = col.minValue
    const hi = col.maxValue
    if (lo != null && hi != null) return "[" + fmt(lo) + "," + fmt(hi) + "]"
    if (lo != null) return ">=" + fmt(lo)
    if (hi != null) return "<=" + fmt(hi)
    return ""
  }

  function parseDuration(text) {
    const m = /^PT(?:([\d.]+)H)?(?:([\d.]+)M)?(?:([\d.eE+-]+)S)?$/.exec(
      text || "",
    )
    if (!m) return undefined
    const [h, mi, s] = m.slice(1).map((x) => (x ? Number(x) : 0))
    return h * 3600 + mi * 60 + s
  }

  function crateToManifest(crate) {
    const byId = {}
    for (const e of crate["@graph"] || []) byId[e["@id"]] = e
    const get = (ref) => byId[refId(ref)] || {}
    const root = byId["./"] || {}
    const actions = {} // result file @id -> CreateActions
    for (const e of Object.values(byId)) {
      if (!typesOf(e).includes("CreateAction")) continue
      for (const r of asList(e.result)) (actions[refId(r)] ||= []).push(e)
    }
    // Name of a referenced series; file name fallback when dangling.
    const seriesName = (ref) => {
      const id = refId(ref) || ""
      if (byId[id]) return byId[id].name
      return decodeURIComponent(id.split("/").pop()).replace(/\.parquet$/, "")
    }

    function trackDef(s) {
      const stype = seriesType(s)
      const cols = asList(s.variableMeasured).map(get).sort(byPosition)
      const def = {
        type: "mava:" + stype,
        description: s.description || "",
        columns: cols.map((c) => c.name),
      }
      if (s.hasParent) def.parent = seriesName(s.hasParent)
      for (const act of actions[s["@id"]] || []) {
        // The sources are a set; list them in series (position) order.
        const srcs = asList(act.object)
          .sort(
            (a, b) =>
              byPosition(get(a), get(b)) ||
              (refId(a) || "").localeCompare(refId(b) || ""),
          )
          .map(seriesName)
        if (srcs.length) def.derived_from = srcs
        if (act.derivationMethod) def.method = act.derivationMethod
      }
      // Tool name -> tool settings, kept as JSON text on the series (as in 0.2).
      if (s.toolDataModel) def.tool_data_model = JSON.parse(s.toolDataModel)
      if (stype === "ObservationSeries" || stype === "RegionSeries") {
        def.dimensions = {}
        for (const c of cols) {
          if (!typesOf(c).includes("Dimension")) continue
          const d = { description: c.description || "" }
          const r = rangeStr(c)
          if (r) d.range = r
          def.dimensions[c.name] = d
        }
        if (s.samplingInterval != null)
          def.sampling_interval_seconds = s.samplingInterval
      }
      return def
    }

    const tracks = {} // global by name, first video wins (writer keeps them equal)
    const videos = []
    const videoEntities = asList(root.about)
      .map(get)
      .filter((v) => typesOf(v).includes("VideoObject"))
      .sort(byPosition)
    for (const v of videoEntities) {
      const video = { id: decodeURIComponent(v["@id"]).replace(/^#/, "") }
      video.src = v.contentUrl
      if (v.name) video.title = v.name
      if (v.width != null) video.width = Number(v.width)
      if (v.height != null) video.height = Number(v.height)
      if (v.frameRate != null) video.fps = v.frameRate
      const dur = parseDuration(v.duration)
      if (dur != null) video.duration_seconds = dur
      video.files = {}
      const seriesEntities = asList(root.hasPart)
        .map(get)
        .filter((s) => seriesType(s) && refId(s.about) === v["@id"])
        .sort(byPosition)
      for (const s of seriesEntities) {
        video.files[s.name] = decodeURIComponent(s["@id"]) // ZIP entry path
        if (!tracks[s.name]) tracks[s.name] = trackDef(s)
      }
      videos.push(video)
    }
    const profile = get(root.conformsTo)
    const pid = (get(root.identifier).value || "").replace(/^urn:uuid:/, "")
    return {
      version: profile.version || "0.3",
      created: root.datePublished,
      description: root.description,
      package_id: pid || undefined,
      tracks,
      videos,
    }
  }

  /** Pick the metadata file of a package; returns {fileName, toManifest}. */
  const FORMATS = [
    { fileName: "ro-crate-metadata.json", toManifest: crateToManifest },
    { fileName: "manifest.json", toManifest: (m) => m },
  ]

  const api = { FORMATS, crateToManifest }
  if (typeof module !== "undefined") module.exports = api
  else globalThis.mavaAdapter = api
})()
