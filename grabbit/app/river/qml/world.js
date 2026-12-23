// The river's world: where things stand, what is on the water, and one step of its movement.
//
// Included by River.qml (so it sees that file's ids). Python never runs per frame: it hands over
// a new state twice a second (`take`), and `frame` does the rest. A stream is described by a few
// numbers that go to the shaders as they are; the shape of the water is worked out there.
// Lengths are window pixels; `G.s` is the scale of the whole drawing (1 at 1280 x 800).

const TAU = Math.PI * 2;
const TONE = [2, 3, 1, 2, 0, 2, 3, 1];
const DEPTH = [0, 1, 3, 2];
const ORDER = TONE.map((t, i) => [DEPTH[t], i]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[1]);
const SLOT = [-0.62, 0.36, 0.88, -0.12, -0.88, 0.62, -0.38, 0.12];
const BODY = [1.25, 0.9, 1, 1.15, 0.7, 1.05, 0.62, 0.85];
const SHEETS = 8;

const clamp = (x, a, b) => x < a ? a : x > b ? b : x;
const lerp = (a, b, t) => a + (b - a) * t;
const ease = (a, b, x) => { x = clamp((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };

let seed = 11;
const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };

class Spring {
    constructor(x, k, c) { this.x = this.to = x; this.v = 0; this.k = k || 150; this.c = c || 21; }
    step(dt) {
        const n = dt > 0.02 ? Math.min(8, Math.ceil(dt / 0.012)) : 1, h = dt / n;
        for (let i = 0; i < n; i++) { this.v += ((this.to - this.x) * this.k - this.v * this.c) * h; this.x += this.v * h; }
        if (Math.abs(this.to - this.x) < 0.02 && Math.abs(this.v) < 0.02) { this.x = this.to; this.v = 0; }
        return this.x;
    }
    jump(x) { this.x = this.to = x; this.v = 0; }
    get still() { return this.x === this.to && this.v === 0; }
}

/* ---------- where things stand ---------- */
const G = { W: 1280, H: 800, s: 1, compact: false, neck: { a: 512, c: 408, full: 150 }, stone: { l: 134, r: 152, t: 47 }, col: {}, bank: {} };
const S = { run: [], held: [], shelf: [], column: [], order: [], first: true, resized: true, dirty: true, now: 0, dry: 0, focus: 0, bankShow: 1, pour: "", motion: true, opened: false };
const items = new Map();    // every download that has a place at Now, by id
const ghosts = [];          // water that is running out
const springs = new Map();  // site -> the disc it springs from
const spawn = new Map();    // id -> where a new one comes from
const cam = new Spring(0, 62, 14.5);
const bank = { gap: new Spring(150, 190, 19), nudge: new Spring(0, 200, 13), top: 0, bot: 0, held: false };
const finger = { a: -1e6, c: -1e6, near: 0, want: 0, vc: 0, stir: new Spring(0, 120, 9), at: 0 };
const rings = [{ g: 0 }, { g: 0 }, { g: 0 }];
let state = null, ringNext = 0, sheetNext = 0;

function measure(W, H, top) {
    G.W = Math.max(320, W); G.H = Math.max(300, H); G.top = top;
    const s0 = clamp(Math.min(W / 1280, H / 800), 0.7, 1.7);
    G.compact = W / s0 < 1000 || H / s0 < 740;
    const s = G.s = G.compact ? 0.7 : s0;
    if (G.compact) {
        const colW = clamp(W * 0.44, 228, 420), foot = 34;
        G.neck = { a: W * 0.29, c: lerp(top + 98, H - foot - 40, 0.42), full: clamp(H * 0.19, 66, 110) };
        G.stone = { l: Math.min(86, W * 0.13), r: Math.min(96, W * 0.145), t: 26 };
        G.neckW = 76;
        G.col = { x: W - 12 - colW, w: colW, top: top + 8, bottom: H - foot - 6 };
        G.bank = { x: 16, y: H - 6, w: 0 };
        G.spring = Math.min(44, W * 0.075);
        G.numeral = clamp(H * 0.17, 64, 112);
    } else {
        G.neck = { a: W * 0.392, c: H * 0.505, full: 152 * s };
        G.stone = { l: 134 * s, r: 152 * s, t: 47 * s };
        G.neckW = 130 * s;
        G.col = { x: W - 28 * s - 200 * s - 16 * s - 208 * s, w: 424 * s, top: 92 * s, bottom: H - 46 * s };
        G.bank = { x: 40 * s, y: H - 92 * s, w: W - 28 * s - 424 * s - 96 * s };
        G.spring = 92 * s;
        G.numeral = 190 * s;
    }
    G.span = [W - (G.compact ? 90 : 150 * s), W];
    if (state) bank.gap.jump(gapFor(state.limit));
    S.dirty = S.resized = true;
}

/* how far apart the banks stand is the speed limit */
const TIGHT = () => 20 * G.s;
function gapFor(limit) {
    const f = G.neck.full, z = TIGHT();
    return limit ? z + (f - z) * 0.94 * Math.sqrt(clamp(limit / state.full, 0, 1)) : f;
}
function limitFor(gap) {
    const f = G.neck.full, z = TIGHT(), q = clamp((gap - z) / ((f - z) * 0.94), 0, 1.07);
    return q > 1.02 ? 0 : Math.max(65536, state.full * q * q);
}
const strength = speed => Math.sqrt(clamp(speed / (state.best * 0.39), 0, 2.6));
const belly = q => q < 0 ? Math.pow(Math.max(0, 1 - Math.pow(-q, 2.7)), 0.5) : Math.pow(Math.max(0, 1 - Math.pow(q, 1.9)), 0.72);

/* ---------- a stream ---------- */
class Stream {
    constructor(ink) {
        this.ink = ink; this.seed = rnd() * 10; this.turn = rnd() * 6; this.run = rnd() * 900; this.flow = 0;
        this.strands = [];
        for (let i = 0; i < 8; i++) this.strands.push({
            a: i / 8 * TAU + (rnd() - 0.5) * 0.7, b: rnd() * TAU, c: rnd() * TAU, k: 0.75 + rnd() * 0.5,
            m: BODY[i] * (0.85 + rnd() * 0.3), slot: SLOT[i], tone: TONE[i], glint: rnd() * TAU, long: rnd(), stray: rnd() * 2 - 1,
            thick: 1, snap: 0, part: -1,
        });
        this.A = { a: 0, c: 0, out: 0 }; this.B = { a: 0, c: 0, h: 20 }; this.C = { a: 1, c: 0, h: 60, run: 30 };
        this.up = this.down = 0; this.sag = 0; this.curl = 0; this.tail = 0; this.head = 1; this.torn = 1; this.free = false;
        this.surge = -1; this.surgeG = 0; this.alpha = 1; this.pull = null; this.L = 600; this.view = null; this.bed = null; this.dressed = "";
    }
    /* the length of the way, near enough: the shader follows the same curve */
    measure() {
        let L = 0, x = this.A.a, y = this.A.c;
        for (let i = 1; i <= 22; i++) { const p = this.way(i / 22), dx = p[0] - x, dy = p[1] - y; L += Math.sqrt(dx * dx + dy * dy); x = p[0]; y = p[1]; }
        this.L = Math.max(60, L);
    }
    way(u) {
        const { A, B, C } = this, endA = C.a - C.run, first = u <= 0.4545, t = first ? u / 0.4545 : Math.min(1, (u - 0.4545) / 0.4773), t2 = t * t, t3 = t2 * t;
        const h1 = 2 * t3 - 3 * t2 + 1, h2 = t3 - 2 * t2 + t, h3 = 1 - h1, h4 = t3 - t2, un = G.s;
        let a, c;
        if (first) { const d = B.a - A.a; a = h1 * A.a + h2 * d * 0.92 + h3 * B.a + h4 * d * 0.9; c = h1 * A.c + h2 * A.out + h3 * B.c; }
        else { const d = endA - B.a; a = h1 * B.a + (h2 + h4) * d * 1.05 + h3 * endA; c = h1 * B.c + h3 * C.c; }
        if (u > 0.9318) a = lerp(endA, C.a, (u - 0.9318) / 0.0682);
        const q = (a - B.a) / G.neckW, e = ease(0, 0.14, u) * ease(1, 0.84, u) * (1 - 0.94 * Math.exp(-q * q * 1.1));
        c += e * un * (1 + this.sag * 0.8) * (13 * Math.sin(u * 8 - this.turn * 1.4 + this.seed) + 7 * Math.sin(u * 15 - this.turn * 2.3 + this.seed * 2));
        c += this.sag * un * 46 * e * Math.sin(Math.PI * clamp(first ? u * 2 : u * 2 - 1, 0, 1));
        return [a, c];
    }
    /* where a loose, curled end hangs */
    end() {
        if (this.pull && this.pull.f > 0.5) return [this.pull.a, this.pull.c];
        const un = G.s, roll = Math.min(150 * un, (this.head - this.tail) * this.L * 0.7), u0 = this.head - roll / this.L, p = this.way(u0), b = this.way(u0 - 0.004);
        if (this.curl < 0.01) return this.way(this.head);
        const th0 = Math.atan2(p[1] - b[1], p[0] - b[0]); let x = 0, y = 0;
        for (let i = 0; i < 12; i++) { const g = (i + 0.5) / 12, th = th0 - this.curl * 2.8 * g * g; x += Math.cos(th) / 12; y += Math.sin(th) / 12; }
        return [p[0] + x * roll, p[1] + y * roll];
    }
    /* the upper and lower edge of the water at u, near enough to take hold of it */
    edges(u) {
        const p = this.way(u), un = G.s, L = this.L, s = u * L; let lo = 1e9, hi = -1e9;
        const q0 = Math.max(0, Math.abs(p[0] - this.B.a) - G.neckW * 0.24) / (G.neckW * 0.72), nk = Math.exp(-q0 * q0 * 2);
        const ok = 0.1 + 0.9 * ease(0, Math.min(230 * un, L * 0.22), s), endL = Math.min(190 * un, L * 0.2), ek = this.free ? 0 : ease(L - endL, L - 4 * un, s);
        const wide = lerp(this.up, this.down, ease(-G.neckW * 0.5, G.neckW * 0.7, p[0] - this.B.a));
        for (const st of this.strands) {
            if (st.thick < 0.08) continue;
            const th = st.a + s * 0.0041 / un - this.turn * 1.5, wave = 0.8 * Math.sin(th) + 0.27 * Math.sin(st.b + s * 0.0085 / un * st.k - this.turn * 2.4);
            const grow = 1 + 0.34 * Math.sin(s / un * 0.0062 - this.turn * 1.5 + this.seed * 3) * ease(80 * un, 260 * un, s) * (1 - nk) * (1 - ek);
            let off = wave * wide * 0.5 * ok * grow; off += (st.slot * this.B.h - off) * nk; off += (wave * this.C.h * 0.5 - off) * ek;
            let t = wide * 0.115 * st.m * st.thick * (0.42 + 0.8 * (0.5 + 0.5 * Math.sin(th * 0.5 + st.c))) * (0.5 + 0.5 * ok); t += (this.B.h * 0.155 * st.m * st.thick - t) * nk;
            lo = Math.min(lo, p[1] + off - t); hi = Math.max(hi, p[1] + off + t);
        }
        return lo > hi ? [p[1], p[1]] : [lo, hi];
    }
    step(dt) {
        this.run += this.flow * dt; this.turn += dt * (this.free ? 0.1 : 0.3 + this.flow / G.s * 0.0011);
        if (this.turn > 6000) this.turn -= 6000;
        if (this.surge >= 0 && (this.surge += dt * 1.25) > 1.3) this.surge = -1;
        this.measure();
    }
    /* cuts the water at u: this keeps the upper piece, the lower one is given back */
    split(u) {
        const low = new Stream(this.ink);
        for (const k of ["seed", "up", "down", "sag", "run", "turn", "flow", "head", "L"]) low[k] = this[k];
        Object.assign(low.A, this.A); Object.assign(low.B, this.B); Object.assign(low.C, this.C); low.tail = u; low.torn = 0;
        this.strands.forEach((st, i) => { low.strands[i] = Object.assign({}, st); });
        this.head = u; this.free = true; const p = this.way(u); ring(p[0], p[1], 26);
        return low;
    }
    drop() { if (this.view) { this.view.destroy(); this.view = null; } if (this.bed) { this.bed.destroy(); this.bed = null; } }
}

const mat = v => Qt.matrix4x4(...v);
const vec = (a, b, c, d) => Qt.vector4d(a, b, c, d);
const pick = (st, f, g) => mat([...ORDER.map(i => f(st.strands[i])), ...ORDER.map(i => g(st.strands[i]))]);

/* hands a stream's numbers to its drawing */
function show(st, dotted) {
    if (!st.view) { const sheet = sheetNext++ % SHEETS; st.sheet = sheet; st.view = streamView.createObject(root.sheet(sheet)); }
    const v = st.view, un = G.s, ink = state.tones[st.ink], live = st.strands;
    if (st.dressed !== st.ink + ":" + S.night) {
        st.dressed = st.ink + ":" + S.night;
        v.turns = pick(st, q => q.a, q => q.b); v.phases = pick(st, q => q.c, q => q.k); v.bodies = pick(st, q => q.m, q => q.slot); v.ends = pick(st, q => q.glint, q => q.long);
        const own = q => q.ink === undefined ? q.tone : q.tone;
        v.tone0 = ink[0]; v.tone1 = ink[1]; v.tone2 = ink[2]; v.tone3 = ink[3]; v.pencil = root.look.text; st.key = "";
    }
    const key = live.map(q => q.thick.toFixed(3) + q.snap.toFixed(3)).join();
    if (st.key !== key) { st.key = key; v.live = pick(st, q => q.thick, q => q.tone); v.torn = pick(st, q => q.stray, q => q.snap); }
    v.x = -cam.x; v.visible = st.alpha > 0.01;
    v.spring = vec(st.A.a, st.A.c, st.A.out, un); v.neck = vec(st.B.a, st.B.c, st.B.h, G.neckW); v.mouth = vec(st.C.a, st.C.c, st.C.h, st.C.run);
    v.body = vec(st.up, st.down, st.sag, st.curl); v.reach = vec(st.tail, st.head, st.torn, st.free ? 1 : 0);
    v.motion = vec(st.turn, st.run / un, st.seed, st.L); v.swell = vec(st.surge, st.surgeG, 1, st.calm ? 1 : 1 - S.dry);
    v.banks = vec(bank.top, bank.bot, G.stone.l, G.stone.r); v.fine = vec(G.stone.t, root.pixel, st.quiet ? 0 : finger.stir.x, 0);
    v.finger = vec(finger.a, finger.c, S.motion ? finger.near : 0, 0); v.pull = st.pull ? vec(st.pull.a, st.pull.c, st.pull.f, 0) : vec(0, 0, 0, 0);
    v.ring0 = ringVec(rings[0]); v.ring1 = ringVec(rings[1]); v.ring2 = ringVec(rings[2]); v.opacity = st.alpha;
    if (dotted) {
        if (!st.bed) { st.bed = streamView.createObject(root.bedLayer, { dotted: true }); st.bed.live = Qt.matrix4x4(1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0); }
        const b = st.bed; b.x = -cam.x; b.visible = !(st.pull && st.pull.f > 0.3) && st.C.a > st.A.a + 80;
        b.spring = v.spring; b.neck = v.neck; b.mouth = v.mouth; b.body = vec(0, 0, st.sag, 0); b.reach = vec(Math.min(0.96, st.head + 0.03), 0.985, 1, 1); b.motion = v.motion; b.swell = vec(-1, 0, 1, 1);
        b.banks = v.banks; b.fine = vec(G.stone.t, root.pixel, 0, 1); b.pencil = root.look.text; b.tone2 = root.look.text; b.opacity = 0.45;
    } else if (st.bed) st.bed.visible = false;
}
const ringVec = r => r.g ? vec(r.a, r.c, r.t, r.g) : vec(0, 0, 0, 0);
function ring(a, c, g) { if (!S.motion) return; const r = rings[ringNext++ % 3]; r.a = a; r.c = c; r.g = g; r.t = 0; }

/* ---------- who is on stage ---------- */
class Item {
    constructor(job) {
        this.job = job; this.stream = null; this.role = ""; this.leave = null; this.lane = null; this.laneW = 0; this.out = null; this.t = 0; this.fresh = true; this.settled = false;
        this.x = new Spring(0); this.y = new Spring(0); this.w = new Spring(96); this.h = new Spring(54);
        this.level = new Spring(job.share || 0, 60, 14); this.lift = new Spring(0, 220, 18); this.split = new Spring(0, 90, 16);
        this.head = new Spring(0, 70, 11); this.curl = new Spring(0, 60, 9); this.pull = null; this.show = 1; this.flow = 0; this.clock = rnd() * 9; this.drop = { at: 0.5, g: 0, t: 0 };
        this.vx = 0; this.tilt = new Spring(0, 90, 7);
        this.view = fileView.createObject(root.filesLayer, { it: this, job: job }); this.edgeAt = null;
    }
    set(job) { this.job = job; this.view.job = job; this.level.to = job.share || 0; }
    setRole(role) { if (this.role !== role) { this.role = role; this.view.role = role; } }
    jump(x, y, w, h) { this.x.jump(x); this.y.jump(y); this.w.jump(w); this.h.jump(h); }
    go(x, y, w, h) { this.x.to = x; this.y.to = y; this.w.to = w; this.h.to = h; }
    splash(at, g) { this.drop = { at: at, g: g, t: 0 }; }
    gone() { if (this.stream) this.stream.drop(); this.view.destroy(); items.delete(this.job.id); }
}

/* a new state from Python */
function take(next) {
    const was = state; state = next; S.dirty = true;
    if (!was) bank.gap.jump(gapFor(next.limit));
    if (S.night !== root.look.night) S.night = root.look.night;
    const jobs = new Map(); for (const list of [next.run, next.held, next.shelf]) for (const j of list) jobs.set(j.id, j);
    if (next.closer) jobs.set(next.closer.id, next.closer);
    for (const it of items.values()) {
        const j = jobs.get(it.job.id); if (!j) continue; const before = it.job.status; it.set(j);
        if (before !== j.status && it.stream && !it.leave) {
            if (j.status === "paused" && !it.stream.free) cut(it, it.cutAt);
            else if (j.status === "failed" && !it.stream.free) { cut(it, 0.62); it.curl.v = 0; }
            else if (j.status === "running" && it.stream.free) { it.stream.surge = 0; it.stream.surgeG = 0.9; }
            it.cutAt = undefined;
        }
    }
    if (was && was.online !== next.online && next.online) for (const it of items.values()) if (it.stream && !it.stream.free) { it.stream.surge = 0.001; it.stream.surgeG = 1.3; }
}

function reconcile() {
    S.dirty = false; const { s } = G;
    const rank = j => { const i = S.order.indexOf(j.id); return i < 0 ? 1e6 : i; };
    const by = list => list.map((j, i) => [rank(j), i, j]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[2]);
    const run = state.run.slice();
    for (const it of items.values()) {
        const id = it.job.id, fate = state.left[id];
        if (it.leave && it.leave.kind === "finish" && !it.leave.off && !run.some(j => j.id === id)) run.push(it.job);
        else if (!it.leave && fate === "done" && it.role !== "shelf") { it.leave = { kind: "finish", t: 0, full: 0 }; it.job = Object.assign({}, it.job, { share: 1, status: "done" }); it.view.job = it.job; it.level.to = 1; run.push(it.job); }
    }
    S.run = by(run);
    const rowH = G.compact ? 72 : 118 * s, heldH = G.compact ? 56 : 74 * s, free = G.col.bottom - G.col.top - run.length * rowH;
    const fits = clamp(Math.floor(free / heldH), run.length ? (state.held.length ? 1 : 0) : 4, run.length ? 3 : 6);
    S.held = by(state.held).slice(0, fits); S.moreHeld = state.heldCount - S.held.length;
    const room = G.compact ? 0 : Math.max(1, Math.floor((G.bank.w + 20 * s) / (236 * s))); S.shelf = S.focus ? state.shelf.slice(0, Math.max(1, Math.min(room, Math.floor((G.W - closeW() - 98 * s) / (236 * s))))) : state.shelf.slice(0, room);
    if (S.focus) { const c = state.closer; if (!c || c.id !== S.focus || c.status === "done") { if (!items.get(S.focus)?.leave) S.focus = 0; } else if (![...S.run, ...S.held, ...S.shelf].some(j => j.id === c.id)) (c.status === "queued" ? S.shelf : S.held).push(c); }
    S.column = [...S.run, ...S.held]; S.order = S.column.map(j => j.id);
    const on = new Set([...S.column, ...S.shelf].map(j => j.id));
    for (const j of [...S.column, ...S.shelf]) { const it = items.get(j.id); if (!it) items.set(j.id, new Item(j)); else if (it.leave && it.leave.kind !== "finish") it.leave = null; }
    for (const [id, it] of items) if (!on.has(id) && !it.leave) it.leave = { kind: state.left[id] === "removed" ? "remove" : "away", t: 0 };
    for (const it of items.values()) it.split.to = S.focus === it.job.id ? 1 : 0;
    place(); S.first = false; S.resized = false; root.arranged();
}

const closeW = () => G.compact ? Math.min(G.W * 0.5, 420) : Math.min(490 * G.s, G.W - G.neck.a - 230 * G.s - 28 * G.s);

function seat(it, x, y, w, h) {
    if (S.lifted === it) { it.home = [x, y, w, h]; return; }
    if (it.fresh) {
        it.fresh = false; const f = spawn.get(it.job.id); spawn.delete(it.job.id);
        if (S.first || S.resized || !S.motion) it.jump(x, y, w, h);
        else { if (f) it.jump(f.x, f.y, f.w, f.h); else it.jump(-w - 40 * G.s, G.H - 78 * G.s, w, h); it.go(x, y, w, h); }
    } else if (S.resized || !S.motion) it.jump(x, y, w, h); else it.go(x, y, w, h);
}

function place() {
    const { s, H, col } = G, focus = S.focus && items.get(S.focus);
    if (focus) { placeClose(focus); placeSprings(); return; }
    const { run, held, shelf } = S, avail = col.bottom - col.top; let y = col.top;
    const hu = G.compact ? 56 : run.length ? 82 * s : clamp(avail / Math.max(1, held.length), 82 * s, 128 * s);
    const ru = Math.min(G.compact ? 84 : 160 * s, (avail - held.length * hu) / Math.max(1, run.length)), tight = G.compact || ru < 132 * s;
    for (const j of run) {
        const it = items.get(j.id), ph = Math.max(20, Math.min(G.compact ? 54 : 117 * s, ru - (tight ? 16 : 26) * s)), w = ph * 16 / 9;
        if (!it.leave) it.setRole(tight ? "tight" : "run"); if (!(it.leave && it.leave.off)) seat(it, col.x, y, w, ph);
        it.view.textX = (tight ? w : 208 * s) + 14 * s; it.view.room = col.w - it.view.textX; it.view.rowH = ru; y += ru;
    }
    y += run.length ? 6 * s : 0;
    for (const j of held) { const h = G.compact ? 40 : Math.min(94 * s, hu - 26 * s), w = h * 16 / 9, it = items.get(j.id); if (!it.leave) it.setRole("held"); seat(it, col.x, y, w, h); it.view.textX = w + 14 * s; it.view.room = col.w - it.view.textX; it.view.rowH = hu; y += hu; }
    S.belowColumn = y;
    placeShelf(shelf); placeSprings();
}
function placeShelf(list) { const { s } = G; list.forEach((j, i) => { const it = items.get(j.id); it.setRole("shelf"); seat(it, G.bank.x + i * 236 * s, G.bank.y, 96 * s, 54 * s); it.view.textX = 108 * s; it.view.room = 124 * s; it.view.rowH = 80 * s; }); }

/* one file looked at closely: it grows, the others stay readable in a row beneath it */
function placeClose(it) {
    const { s, W, H } = G, fw = closeW(), fh = G.compact ? Math.min(fw * 9 / 16, H * 0.27) : fw * 9 / 16, edge = G.compact ? 12 : 28 * s, x = W - edge - fw, y = G.compact ? G.top + 6 : 84 * s;
    G.close = { x: x, y: y + fh + 12 * s, w: fw, h: root.closerHeight }; if (!it.leave) it.setRole("focus"); if (!(it.leave && it.leave.off)) seat(it, x, y, G.compact ? fh * 16 / 9 : fw, fh);
    const rest = S.column.filter(j => j !== it.job && j.id !== it.job.id), live = rest.filter(j => j.status === "running").length, top = G.close.y + G.close.h + 14 * s, room = H - (G.compact ? 38 : 46 * s) - top;
    const fit = Math.max(0, Math.min(rest.length, Math.floor(room / (G.compact ? 40 : 50 * s)))), u = Math.min(68 * s, room / Math.max(1, fit)); let yy = top;
    rest.forEach((j, i) => { const o = items.get(j.id), h = Math.max(16, Math.min(54 * s, u - 8 * s)); if (o.leave && o.leave.off) return; if (!o.leave) o.setRole(i >= fit ? "hide" : "mini"); seat(o, x, i >= fit ? H + 20 * s : yy, h * 16 / 9, h); o.view.textX = h * 16 / 9 + 14 * s; o.view.room = fw - o.view.textX; o.view.rowH = u; if (i < fit) yy += u; });
    placeShelf(S.shelf.filter(j => j.id !== it.job.id));
}

/* the springs: the sites that have something to give */
function placeSprings() {
    const { s, H } = G, sites = new Map(), count = (j, k) => { const v = sites.get(j.site) || { run: 0, held: 0, wait: 0, ink: j.ink }; v[k]++; sites.set(j.site, v); };
    for (const j of S.run) count(j, "run"); for (const j of S.held) count(j, "held");
    for (const w of state.sites) { const v = sites.get(w.site); if (v) v.wait = w.count; else if (sites.size < (G.compact ? 4 : 7)) sites.set(w.site, { run: 0, held: 0, wait: w.count, ink: w.ink }); }
    const rests = id => state.breaks[id] > 0, list = [...sites].sort((a, b) => (b[1].run - a[1].run) || (rests(b[0]) - rests(a[0])) || (b[1].held - a[1].held));
    const size = (v, id) => v.run ? 1.62 : v.held || rests(id) ? 0.86 : 0.4, total = list.reduce((t, [id, v]) => t + size(v, id), 0);
    const y0 = G.compact ? G.top + 26 : 176 * s, span = Math.min(G.compact ? H - G.top - 92 : H - 326 * s, total * 108 * s); let at = y0;
    for (const [id, v] of list) {
        const h = size(v, id) / total * span, y = at + h / 2; at += h; let d = springs.get(id);
        if (!d) { d = { id: id, x: new Spring(G.spring, 120, 17), y: new Spring(y, 120, 17), r: new Spring(0, 190, 13) }; d.view = springView.createObject(root.springsLayer, { site: id, ink: v.ink }); springs.set(id, d); }
        const main = v.run || v.held || rests(id), small = G.compact ? 0.72 : 1;
        d.x.to = main ? G.spring : G.compact ? 22 : 58 * s; d.y.to = y; d.v = v;
        d.r.to = Math.min(h * 0.42, (v.run ? 30 + 6 * Math.min(4, v.run) : v.held || rests(id) ? 17 : 10) * s * small); if (S.first || S.resized || !S.motion) { d.x.jump(d.x.to); d.y.jump(y); d.r.jump(d.r.to); }
        d.view.aside = !main; d.view.rest = state.breaks[id] || 0; d.view.beat = v.run > 0;
    }
    for (const [id, d] of springs) if (!sites.has(id)) { d.r.to = 0; d.v = null; }
}

/* ---------- the streams ---------- */
function lanes() {
    const run = S.run.map(j => items.get(j.id)).filter(it => it && it.stream && !it.stream.free), n = run.length; if (!n) return;
    const seq = run.map((_, i) => i); for (let i = 1; i + 1 < n; i += 2) [seq[i], seq[i + 1]] = [seq[i + 1], seq[i]];
    const wide = it => Math.max(9 * G.s, it.stream.down), room = (bank.bot - bank.top) * 0.86, sum = run.reduce((t, it) => t + wide(it), 0); let c = (bank.top + bank.bot) / 2 - room / 2;
    for (const i of seq) { const it = run[i], h = room * wide(it) / sum; it.laneTo = c + h / 2; it.laneH = h / 2 * 1.16; c += h; }
}

/* everything that shapes a stream follows from its download */
function flowOf(it, dt, from) {
    const { s } = G, j = it.job, st = it.stream, d = springs.get(j.site), done = it.leave && it.leave.kind === "finish", held = !done && j.status !== "running";
    const soft = t => S.motion ? 1 - Math.exp(-dt / t) : 1, r = strength(j.speed), wet = 1 - S.dry, press = state.limit ? 1 - Math.sqrt(clamp(state.limit / state.full, 0, 1)) : 0;
    const slim = G.compact ? 0.62 : 1; st.ink = j.ink;
    const down = done ? st.down : held ? 54 * s * slim : Math.max(8, 134 * r * slim) * s;
    const up = done ? st.up : held ? (j.status === "failed" ? 46 : 60) * s * slim : Math.max(15, (146 + 40 * press) * slim * Math.pow(r, 0.72 - 0.4 * press)) * s;
    st.down += ((down * wet + 12 * s * S.dry) - st.down) * soft(0.32); st.up += ((up * wet + 26 * s * S.dry) - st.up) * soft(0.42);
    const pace = done ? 620 * s : held ? 0 : j.speed > 1000 ? (70 + 370 * Math.min(1.5, r)) * s * wet : 26 * s * wet; st.flow += (pace - st.flow) * soft(held ? 0.12 : 0.35);
    st.sag += ((held || done ? 0 : clamp(1 - r * 1.3, 0, 1) * 0.8 * (1 - press) * wet) - st.sag) * soft(0.5);
    st.A.a = d ? d.x.x : G.spring; st.A.c = d ? d.y.x : st.A.c;
    if (held) { st.A.out += (170 * s - st.A.out) * soft(0.3); it.laneTo = bank.bot + G.stone.t + (92 + 34 * S.held.indexOf(j)) * s; if (G.compact) it.laneTo = Math.min(it.laneTo, G.col.bottom - 10); it.laneH = 20 * s; }
    else if (!done) { const k = from[j.site] = (from[j.site] || 0) + 1, m = d && d.v ? d.v.run : 1, want = (m > 1 ? ((k - 1) / (m - 1) - 0.5) * 420 : 170) * s * (G.compact ? 0.6 : 1); it.out = it.out == null ? want : it.out + (want - it.out) * soft(0.25); st.A.out = it.out; }
    if (it.lane == null) { it.lane = it.laneTo ?? G.neck.c; it.laneW = it.laneH || 20 * s; }
    it.lane += ((it.laneTo ?? it.lane) - it.lane) * soft(0.16); it.laneW += ((it.laneH || it.laneW) - it.laneW) * soft(0.16);
    st.B.a = G.neck.a; st.B.c = it.lane; st.B.h = it.laneW;
    const vh = it.h.x; st.C.a = Math.max(it.x.x + 3, G.neck.a + (G.compact ? 70 : 170 * s)); st.C.c = it.y.x + vh * 0.5; st.C.run = 34 * s;
    const pour = it.pull != null ? it.pull * 2 : st.down * 1.02; st.C.h += (clamp(it.pull != null ? pour : Math.min(pour, (vh - st.down * 0.36) * 0.92), 5 * s, 400) - st.C.h) * soft(it.pull != null ? 0.05 : 0.2);
    /* how far the water reaches */
    if (held) {
        st.free = true; const rest = (j.status === "failed" ? 196 : 262) * s * (G.compact ? 0.62 : 1) / st.L; it.head.to = rest; if (it.head.x === 0 && it.head.v === 0) it.head.x = st.head;
        if (S.motion) it.head.step(dt); else it.head.jump(rest); st.head = clamp(it.head.x, 0.03, 0.97);
        it.curl.to = j.status === "paused" && !st.pull ? 1 : 0; if (!S.motion) it.curl.jump(it.curl.to); st.curl = clamp(it.curl.step(dt), 0, 1.25);
        if (j.status === "failed") { it.t += S.motion ? dt : 9; for (const q of st.strands) { if (it.t > 0.05 + q.long * 0.85) q.snap += (1 - q.snap) * soft(0.09); } }
        else for (const q of st.strands) q.snap *= 1 - soft(0.12);
    } else if (!done) {
        it.head.x = it.head.v = 0; it.t = 0; for (const q of st.strands) q.snap = q.snap < 0.01 ? 0 : q.snap * (1 - soft(0.12));
        it.curl.x += (0 - it.curl.x) * soft(0.09); it.curl.v = 0; st.curl = it.curl.x < 0.01 ? 0 : it.curl.x; if (st.curl < 0.3) st.free = false;
        if (st.head < 1 && it.waits > S.now) st.head = 0.02;
        else if (st.head < 1) { st.head = S.motion ? Math.min(1, st.head + dt * (0.55 + 1.5 * st.head)) : 1; if (st.head >= 1) { it.splash(0.05, 7); ring(it.x.x, it.y.x + vh / 2, 12); } }
    }
    /* each strand is one connection; when a part is done its strand takes over another */
    const live = j.parts;
    for (const q of st.strands) {
        if (held || done || !live.length) { q.thick += (0.92 - q.thick) * soft(0.3); q.part = -1; continue; }
        if (q.part < 0 || !(live[q.part] > 0)) { const taken = st.strands.map(z => z.part); q.part = live.findIndex((x, i) => x > 0 && !taken.includes(i)); }
        const few = Math.sqrt(8 / clamp(live.length, 1, 8)), want = q.part >= 0 && live[q.part] > 0 ? Math.pow(live[q.part], 0.7) * few : S.dry > 0.5 || !j.speed ? 0.7 : 0;
        q.thick += (want - q.thick) * soft(0.4);
    }
}
function letGo(st, it) { ghosts.push({ st: st, it: it }); if (st.flow < 500 * G.s) st.flow = 500 * G.s; }
function cut(it, u) {
    const st = it.stream; if (!st) return; if (!S.motion) { st.free = true; it.head.x = 0; return; }
    const low = st.split(clamp(u || 0.6, 0.1, 0.94) * st.head); low.down = st.down; letGo(low, it); it.head.x = st.head; it.head.v = -1.6; it.curl.x = 0; it.curl.v = 3; it.t = 0;
}

/* nothing to do: one calm bundle of threads, still there to be played with */
const idle = { st: null, on: false };
function rest(dt) {
    const on = !S.run.length && !S.held.length && !ghosts.length && state.online; if (!idle.st) { if (!on) return; idle.st = new Stream(state.idleInk); idle.st.alpha = S.first ? 1 : 0; idle.st.calm = true; idle.st.strands.forEach(q => { q.thick = 0.62; }); }
    const st = idle.st, { s, W, H } = G; idle.on = on; st.alpha += ((on ? 1 : 0) - st.alpha) * (S.motion ? 1 - Math.exp(-dt / (on ? 0.7 : 0.15)) : 1);
    if (st.alpha < 0.012) { if (!on) { st.drop(); idle.st = null; } return; }
    st.A.a = -30 * s; st.A.c = H * 0.5; st.A.out = 160 * s; st.B.a = G.neck.a; st.B.c = (bank.top + bank.bot) / 2; st.B.h = 30 * s; st.C.a = W + 60 * s; st.C.c = H * 0.44; st.C.h = 90 * s; st.C.run = 30 * s; st.up = st.down = 92 * s * (G.compact ? 0.7 : 1); st.flow = 34 * s; st.free = true; st.step(dt); show(st, false);
}

/* ---------- one frame ---------- */
function frame(dt) {
    if (!state) return; S.now += dt; if (S.dirty) reconcile();
    const { s } = G, soft = t => S.motion ? 1 - Math.exp(-dt / t) : 1;
    S.dry += ((state.online ? 0 : 1) - S.dry) * soft(0.28);
    if (!bank.held) bank.gap.to = gapFor(state.limit); if (S.motion) { bank.gap.step(dt); bank.nudge.step(dt); cam.step(dt); } else { bank.gap.jump(bank.gap.to); cam.jump(cam.to); }
    const shut = G.neck.full - bank.gap.x + bank.nudge.x; bank.top = G.neck.c - G.neck.full / 2 + shut * 0.62; bank.bot = G.neck.c + G.neck.full / 2 - shut * 0.38;
    finger.near += (finger.want - finger.near) * soft(0.09); if (finger.near < 0.004) finger.near = 0; finger.stir.v += finger.vc * dt * 9; finger.stir.step(dt); finger.stir.x = clamp(finger.stir.x, -34 * s, 34 * s); finger.vc *= Math.exp(-dt * 9);
    for (const r of rings) if (r.g) { r.t += dt; if (r.t > 2.6) r.g = 0; }
    for (const [id, d] of springs) { d.x.step(dt); d.y.step(dt); d.r.step(dt); if (d.r.to === 0 && d.r.x < 0.5) { d.view.destroy(); springs.delete(id); continue; } d.view.x = d.x.x; d.view.y = d.y.x; d.view.r = d.r.x; if (d.v && d.v.run) d.view.clock = S.now; }
    for (const it of [...items.values()]) stepItem(it, dt);
    lanes(); const from = {};
    for (const j of S.column) { const it = items.get(j.id); if (it && it.stream) { flowOf(it, dt, from); it.stream.step(dt); if (it.role === "hide" && it.job.status !== "running") it.stream.alpha += (0 - it.stream.alpha) * soft(0.1); else it.stream.alpha += (1 - it.stream.alpha) * soft(0.1); show(it.stream, it.stream.free && !it.leave && it.role !== "hide" && it.job.status !== "running"); handles(it); } else if (it) handles(it); }
    for (let i = ghosts.length - 1; i >= 0; i--) {
        const q = ghosts[i], st = q.st; st.torn = Math.min(1, st.torn + dt * 4); st.tail += dt * (0.7 + st.tail * 1.5); st.flow = 760 * s;
        if (q.it && items.has(q.it.job.id)) { st.C.a = q.it.x.x + 3; st.C.c = q.it.y.x + q.it.h.x / 2; }
        if (st.tail >= 0.985 || !S.motion) { ghosts.splice(i, 1); st.drop(); } else { st.step(dt); show(st, false); }
    }
    rest(dt); furniture(); root.told(dt);
}

function stepItem(it, dt) {
    const j = it.job, { s, W } = G, still = !S.motion, v = it.view;
    for (const q of [it.x, it.y, it.w, it.h, it.level, it.lift, it.split]) still ? q.jump(q.to) : q.step(dt);
    const flow = j.status === "running" ? Math.min(1.4, strength(j.speed)) : 0; it.flow += (flow - it.flow) * (still ? 1 : Math.min(1, dt * 3)); it.clock += dt * (0.5 + it.flow * 1.1); it.drop.t += dt;
    const ax = dt > 0 ? it.x.v : 0; it.tilt.v += clamp((ax - it.vx) * 0.004, -8, 8); it.vx = ax; it.tilt.step(dt);
    const wants = j.status !== "queued" && j.status !== "done";
    if (wants && !it.stream && !it.leave) {
        const st = it.stream = new Stream(j.ink);
        if (j.status !== "running") { st.free = true; it.head.x = 0.05; if (!S.opened || !it.wasQueued) { it.t = 9; it.head.x = 0; st.head = 0.3; it.curl.x = 1; if (j.status === "failed") for (const q of st.strands) q.snap = 1; } }
        else { st.head = S.opened && S.motion ? 0.02 : 1; if (S.wait0 > S.now) it.waits = S.wait0; }
    }
    it.wasQueued = j.status === "queued";
    if (j.status === "queued" && it.stream && !it.leave) { letGo(it.stream, null); it.stream = null; it.lane = null; it.out = null; }
    if (it.leave) {
        const q = it.leave; q.t += dt;
        if (q.kind === "finish") { /* the last water runs in, the picture is full, then it lifts off and drifts downstream */
            if (it.stream) { it.stream.tail = Math.min(1, it.stream.tail + dt * (0.9 + it.stream.tail * 1.6)); if (it.stream.tail >= 0.97 || still) { it.stream.drop(); it.stream = null; it.splash(0.5, -6); it.lift.v += 3; q.full = q.t; } }
            else if (!q.off && q.t > q.full + (still ? 0 : 0.85)) { q.off = true; q.y = it.y.x; it.x.k = 9; it.x.c = 5; it.x.to = W + 420 * s; it.lift.to = 1; S.dirty = true; it.setRole("off"); }
            else if (q.off) { it.y.x = q.y + Math.sin((q.t - q.full) * 4) * 7 * s; it.y.v = 0; if (it.x.x > W + 10 * s || still) { it.gone(); root.landed(); return; } }
        } else { if (it.stream) { letGo(it.stream, null); it.stream = null; } const quick = q.kind === "remove"; if (quick) it.y.to = it.y.x + 26 * s; else it.x.to = -260 * s; it.show = Math.max(0, 1 - q.t * (quick ? 3.6 : 1.8)); if (it.show <= 0 || still) { it.gone(); return; } }
    } else it.show = 1;
    v.x = it.x.x; v.y = it.y.x; v.w = it.w.x; v.h = it.h.x; v.lift = it.lift.x; v.opacity = it.show; v.z = S.lifted === it ? 5 : it.lift.x > 0.05 ? 2 : 0;
    const p = v.vessel; p.clock = it.clock; p.level = it.level.x; p.flow = it.flow; p.splash = vec(it.drop.at, it.drop.g, it.drop.t, it.tilt.x); p.split = it.split.x;
}

function handles(it) { /* the pebble rides on the edge of its stream, the loose end hangs from its cut */
    const st = it.stream, v = it.view, plain = it.role === "run" || it.role === "focus" || (it.role === "tight" && !G.compact);
    const run = !!st && plain && it.job.canLimit && it.job.status === "running" && !it.leave && st.head >= 1 && !st.free, loose = !!st && it.job.status === "paused" && st.free && it.role !== "hide";
    v.pebbleOn = run; v.looseOn = loose;
    if (run) { const p = st.way(0.9), e = st.edges(0.9); let y = it.pull != null ? Math.min(e[0], st.C.c - it.pull) : e[0]; y = Math.max(y, (G.top || 88 * G.s) + 4 * G.s); it.edgeAt = it.edgeAt == null ? y : it.edgeAt + (y - it.edgeAt) * 0.35; v.pebbleX = p[0]; v.pebbleY = it.edgeAt; }
    if (loose) { const p = st.end(); it.looseAt = p; v.looseX = p[0]; v.looseY = p[1]; }
}

function furniture() {
    const { s, neck, stone: t } = G;
    root.camera = cam.x; stoneTop.x = neck.a - t.l; stoneTop.y = bank.top - t.t; stoneLow.x = neck.a - t.l; stoneLow.y = bank.bot;
    speedText.x = neck.a - (G.compact ? t.l * 0.86 : 122 * s); speedText.y = bank.top - t.t - 9 * s - speedText.height; pace.x = neck.a - t.l; pace.y = bank.bot + t.t + 9 * s;
}

/* whether anything still moves; if not, the frames can stop */
function resting() {
    if (!S.motion) return !S.dirty;
    if (S.dirty || ghosts.length || !cam.still || !bank.gap.still || finger.want || finger.near > 0 || bank.held || S.lifted || S.wait0 > S.now) return false;
    if (state && state.online && (state.run.length || idle.on)) return false;
    if (S.dry > 0.01 && S.dry < 0.99) return false;
    for (const it of items.values()) { if (it.leave || !it.x.still || !it.y.still || !it.w.still || !it.lift.still || !it.split.still || (it.stream && (it.stream.pull || it.stream.flow > 2 || !it.head.still || !it.curl.still)) || it.drop.g && it.drop.t < 2) return false; }
    for (const d of springs.values()) if (!d.r.still || !d.y.still) return false;
    for (const r of rings) if (r.g) return false;
    return true;
}
