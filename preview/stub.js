// Mock of the extension APIs so extension/popup.js renders in a plain page.
// ?state=empty|one|many|error|sending
const state = new URLSearchParams(location.search).get("state") ?? "many";
const item = (url, o = {}) => ({ url, kind: "video", contentType: "video/mp4", size: 48_300_000, tabTitle: "Holiday film - Example", ...o });
const long = "A long video title that should be cut off with an ellipsis somewhere";
const sets = {
  empty: [],
  one: [item("https://example.com/media/film-1080p.mp4")],
  many: [
    item("https://example.com/media/film-1080p.mp4"),
    item("https://cdn.example.com/hls/master.m3u8", { kind: "hls", size: null, tabTitle: "Live stream" }),
    item("https://rr1.googlevideo.com/videoplayback?id=abc&itag=137", { key: "abc:137", itag: "137", size: 120_000_000, tabTitle: long }),
    item("https://rr1.googlevideo.com/videoplayback?id=abc&itag=136", { key: "abc:136", itag: "136", size: 64_000_000, tabTitle: long }),
    item("https://www.youtube.com/watch?v=abc", { kind: "page", size: null, tabTitle: "A YouTube video" }),
  ],
};
sets.error = sets.one;
sets.sending = sets.one;
window.chrome = {
  tabs: { query: async () => [{ id: 1 }] },
  storage: {
    local: { get: async () => ({}), set: async () => {} },
    session: { get: async () => ({ "tab:1": sets[state] ?? sets.many }), onChanged: { addListener() {} } },
  },
  runtime: {
    sendMessage: () =>
      state === "sending"
        ? new Promise(() => {})
        : Promise.resolve(state === "error" ? { ok: false, error: "Grabbit is not running" } : { ok: true }),
  },
};
