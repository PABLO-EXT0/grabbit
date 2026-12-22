// The stand-in for a video without a picture: a frame of film leader in the site's two tones
// (the drawn version of grabbit/app/art.py, so a site looks the same in the app and here).
const TONES = [
  ["#3A0A24", "#FF4A8D"],
  ["#0D2436", "#4FB7FF"],
  ["#2B1436", "#B98BFF"],
  ["#36200A", "#FFAB40"],
  ["#0C2B22", "#4BD8A0"],
  ["#371212", "#FF7A5C"],
];
const FILES = new Set(["mp4", "webm", "mkv", "mov", "m4a", "mp3"]);

export async function toneOf(site) {
  const bytes = new TextEncoder().encode(site || "direct");
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-1", bytes));
  return TONES[hash[0] % TONES.length];
}

export function mix([dark, light], share) {
  const channel = (at) => {
    const a = Number.parseInt(dark.slice(at, at + 2), 16);
    const b = Number.parseInt(light.slice(at, at + 2), 16);
    return Math.round(a + (b - a) * share).toString(16).padStart(2, "0");
  };
  return `#${channel(1)}${channel(3)}${channel(5)}`;
}

/** The short word in the middle of the frame. */
export function leaderLabel(item) {
  if (item.kind === "hls" || item.kind === "dash") return item.kind.toUpperCase();
  const fallback = item.kind === "audio" ? "AUDIO" : "VIDEO";
  if (item.kind === "page") return fallback;
  let ext = "";
  try {
    ext = /\.([a-z0-9]+)\/?$/i.exec(new URL(item.url).pathname)?.[1].toLowerCase() ?? "";
  } catch {}
  if (!FILES.has(ext)) ext = /^(?:video|audio)\/(mp4|webm)$/.exec(item.contentType ?? "")?.[1] ?? "";
  return ext ? ext.toUpperCase() : fallback;
}

let count = 0; // gradient ids are per drawing: one inside a hidden element does not paint for others

export function drawLeader(tones, label) {
  const make = (name, attrs, ...children) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    node.append(...children);
    return node;
  };
  const id = `glow${++count}`;
  const stop = (offset, colour) => make("stop", { offset, "stop-color": colour });
  const x = 640;
  const y = 331;
  const ring = (r, width) =>
    make("circle", { cx: x, cy: y, r, fill: "none", stroke: "#fff", "stroke-opacity": 0.75, "stroke-width": width });
  const svg = make(
    "svg",
    { viewBox: "0 0 1280 720", preserveAspectRatio: "xMidYMid slice", class: "leader", "aria-hidden": "true" },
    make(
      "radialGradient",
      { id, gradientUnits: "userSpaceOnUse", cx: x, cy: y, r: 794 },
      stop(0, mix(tones, 0.42)),
      stop(0.55, mix(tones, 0.12)),
      stop(1, mix(["#000000", tones[0]], 0.59)),
    ),
    make("rect", { width: 1280, height: 720, fill: `url(#${id})` }),
    // the hand of the countdown, part of the way round
    make("path", { d: `M${x} ${y}V-600H1800V1300H-200V-20Z`, fill: mix(tones, 0.6), "fill-opacity": 0.22 }),
    make("path", { d: `M0 ${y}H1280M${x} 0V720`, stroke: "#fff", "stroke-opacity": 0.32, "stroke-width": 3 }),
    ring(250, 9),
    ring(212, 4),
    make("circle", { cx: x, cy: y, r: 206, fill: mix(tones, 0.2), "fill-opacity": 0.9 }),
  );
  if (label) {
    const size = { 1: 230, 2: 170, 3: 130, 4: 104 }[label.length] ?? 82;
    const text = make("text", { x, y: y + size * 0.36, "text-anchor": "middle", "font-size": size, fill: "#fff" });
    text.textContent = label;
    svg.append(text);
  }
  return svg;
}
