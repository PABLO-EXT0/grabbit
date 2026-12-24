#version 440
// One stream of the river: eight strands twisted loosely round a centre line.
//
// The mesh is one long strip of 8 x 82 columns and 2 rows: each strand has 80 columns, plus one
// at each end with no width, so that the piece joining it to the next strand has no area. All of
// the water's shape is worked out here from a handful of numbers (see qml/Stream.qml); nothing
// is sent per point. `a` runs along the river (x), `c` lies across it (y), in window pixels.
layout(location = 0) in vec4 qt_Vertex;
layout(location = 1) in vec2 qt_MultiTexCoord0;

layout(location = 0) out vec4 vRun;    // s, side (-1..1), half width, how much of the end is left
layout(location = 1) out vec4 vPhase;  // where the dark side, the lit side and the lines wander
layout(location = 2) out vec3 vInk;
layout(location = 3) out vec3 vDark;
layout(location = 4) out vec3 vLight;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    mat4 turns;    // per strand: phase, second phase
    mat4 phases;   // third phase, second wave's length
    mat4 bodies;   // weight, place side by side in the narrows
    mat4 ends;     // where its glints start, how long it hangs when snapped
    mat4 torn;     // which way it strays when snapped, how far it has snapped (0..1)
    mat4 live;     // how thick it is now (its connection's speed), tone
    vec4 spring;   // a, c, direction out of it, unit
    vec4 neck;     // a, c, half width in it, length of the narrows
    vec4 mouth;    // a, c, half width at the file, straight run before it
    vec4 body;     // width before and after the narrows, sag, curl
    vec4 reach;    // tail, head (0..1 of the way), 1 = its cut is no longer clean, 1 = loose end
    vec4 motion;   // turn, distance run / unit, seed, length
    vec4 swell;    // place and strength of a surge, sheet opacity, wet (0 = pencil lines)
    vec4 banks;    // top, bottom, how far each stone reaches up and down the river
    vec4 fine;     // the stones' thickness, size of a device pixel, stir, 1 = a dry bed
    vec4 finger;   // a, c, near (0..1), -
    vec4 pull;     // a, c, how firmly the loose end is held, -
    vec4 ring0;    // a, c, age, strength
    vec4 ring1;
    vec4 ring2;
    vec4 pencil;
    vec4 tone0;
    vec4 tone1;
    vec4 tone2;
    vec4 tone3;
};

const float STRANDS = 8.0;
const float COLUMNS = 82.0;

float per(mat4 m, int i, int row) {
    int col = i - (i / 4) * 4;
    return m[col][row * 2 + i / 4];
}

float ease(float a, float b, float x) {
    float t = clamp((x - a) / (b - a), 0.0, 1.0);
    return t * t * (3.0 - 2.0 * t);
}

// The centre line at u, 0 to 1 of the whole way: from the spring, through the narrows, to the file.
vec2 way(float u) {
    float un = spring.w, endA = mouth.x - mouth.w;
    float half_ = 0.4545, run = 0.9318;
    bool first = u <= half_;
    float t = first ? u / half_ : min(1.0, (u - half_) / (run - half_));
    float t2 = t * t, t3 = t2 * t;
    float h1 = 2.0 * t3 - 3.0 * t2 + 1.0, h2 = t3 - 2.0 * t2 + t;
    float h3 = 3.0 * t2 - 2.0 * t3, h4 = t3 - t2;
    float d1 = neck.x - spring.x, d2 = endA - neck.x;
    vec2 p;
    if (first) {
        p.x = h1 * spring.x + h2 * d1 * 0.92 + h3 * neck.x + h4 * d1 * 0.9;
        p.y = h1 * spring.y + h2 * spring.z + h3 * neck.y;
    } else {
        p.x = h1 * neck.x + (h2 + h4) * d2 * 1.05 + h3 * endA;
        p.y = h1 * neck.y + h3 * mouth.y;
    }
    if (u > run) p.x = mix(endA, mouth.x, (u - run) / (1.0 - run));
    float q = (p.x - neck.x) / neck.w;
    float calm = 1.0 - 0.94 * exp(-q * q * 1.1);
    float e = ease(0.0, 0.14, u) * ease(1.0, 0.84, u) * calm;
    float turn = motion.x, seed = motion.z;
    p.y += e * un * (1.0 + body.z * 0.8)
        * (13.0 * sin(u * 8.0 - turn * 1.4 + seed) + 7.0 * sin(u * 15.0 - turn * 2.3 + seed * 2.0));
    float hang = first ? u * 2.0 : u * 2.0 - 1.0;
    p.y += body.z * un * 46.0 * e * sin(3.14159 * clamp(hang, 0.0, 1.0));
    return p;
}

// The same with a loose end that is held by a hand, and one that curls up like a fern.
// Gives the place in xy and, in zw, which way "across" points there.
vec4 course(float u) {
    float un = spring.w, len = motion.w;
    vec2 p = way(u);
    vec4 o = vec4(p, 0.0, 1.0);
    if (pull.z > 0.001) {
        float t = clamp((u - reach.x) / max(0.001, reach.y - reach.x), 0.0, 1.0);
        float t2 = t * t, t3 = t2 * t;
        float h1 = 2.0 * t3 - 3.0 * t2 + 1.0, h2 = t3 - 2.0 * t2 + t;
        float h3 = 3.0 * t2 - 2.0 * t3, h4 = t3 - t2;
        float far = length(pull.xy - spring.xy);
        vec2 g = vec2(h1 * spring.x + h2 * far * 0.8 + h3 * pull.x + h4 * far * 0.7,
                      h1 * spring.y + h2 * spring.z * 0.4 + h3 * pull.y
                          + sin(t * 3.14159) * 18.0 * un * (1.0 - min(1.0, far / (700.0 * un))));
        o.xy = mix(p, g, pull.z);
    }
    if (body.w > 0.004) {
        float end = reach.y * len;
        float roll = min(150.0 * un, (reach.y - reach.x) * len * 0.7);
        float f = (u * len - (end - roll)) / max(1.0, roll);
        if (f > 0.0) {
            float u0 = (end - roll) / len;
            vec2 from = way(u0), before = way(u0 - 0.004);
            float th0 = atan(from.y - before.y, from.x - before.x);
            vec2 sum = vec2(0.0);
            float w = f / 12.0;
            for (int i = 0; i < 12; i++) {
                float g = (float(i) + 0.5) * w;
                float th = th0 - body.w * 2.8 * g * g;
                sum += vec2(cos(th), sin(th)) * w;
            }
            float at = th0 - body.w * 2.8 * f * f;
            float m = f * body.w;
            vec2 rolled = from + sum * roll;
            o.xy = mix(rolled, o.xy, pull.z);
            o.z = -sin(at) * m * (1.0 - pull.z);
            o.w = mix(1.0, cos(at), min(1.0, m * 1.6) * (1.0 - pull.z));
        }
    }
    return o;
}

float belly(float q) {
    return q < 0.0 ? pow(max(0.0, 1.0 - pow(-q, 2.7)), 0.5) : pow(max(0.0, 1.0 - pow(q, 1.9)), 0.72);
}

float ringing(vec4 ring, vec2 p, float weight) {
    float un = spring.w;
    if (ring.w == 0.0) return 0.0;
    vec2 d = p - ring.xy;
    float far = length(d), t = ring.z - far / (640.0 * un);
    if (t <= 0.0) return 0.0;
    return ring.w * un * (d.y < 0.0 ? -1.0 : 1.0) * sin(t * 15.0) * exp(-t * 3.6 - far / (330.0 * un))
        * (0.55 + 0.45 * weight);
}

struct Strand {
    float a, b, c, k, m, slot, glint, long_, stray, snap, thick;
};

// Where this strand lies at u, and in z its half width.
vec3 lie(Strand st, float u) {
    float un = spring.w, len = motion.w, turn = motion.x;
    float up = body.x, down = body.y, curl = body.w, s = u * len;
    vec4 at = course(u);
    float loose = reach.w;
    float off0 = max(0.0, abs(at.x - neck.x) - neck.w * 0.24) / (neck.w * 0.72);
    float nk = exp(-off0 * off0 * 2.0) * (1.0 - min(1.0, curl)) * (1.0 - pull.z);
    float ok = 0.1 + 0.9 * ease(0.0, min(230.0 * un, len * 0.22), s);
    float endL = min(190.0 * un, len * 0.2);
    float ek = loose > 0.5 ? 0.0 : ease(len - endL, len - 4.0 * un, s);
    float side = ease(-neck.w * 0.5, neck.w * 0.7, at.x - neck.x);
    float grow = 1.0 + 0.34 * sin(s / un * 0.0062 - turn * 1.5 + motion.z * 3.0)
        * ease(80.0 * un, 260.0 * un, s) * (1.0 - nk) * (1.0 - ek);
    float wide = mix(up, down, side);
    if (swell.x >= 0.0) {
        float z = (u - swell.x) * 6.5;
        wide *= 1.0 + swell.y * exp(-z * z);
    }
    float th = st.a + s * 0.0041 / un - turn * 1.5;
    float wave = 0.80 * sin(th) + 0.27 * sin(st.b + s * 0.0085 / un * st.k - turn * 2.4);
    float off = wave * wide * 0.5 * ok * grow;
    off += (st.slot * neck.z - off) * nk;
    off += (wave * mouth.z * 0.5 - off) * ek;
    float end = reach.y * len;
    off += (st.slot * up * 0.42 - off) * min(1.0, curl) * ease(end - 190.0 * un, end - 20.0 * un, s);
    if (st.snap > 0.0) {
        float e = ease(end - 200.0 * un, end, s);
        off += st.snap * e * e * un * (st.stray * 66.0 + 15.0 * sin(s * 0.045 / un + st.glint));
    }
    float facing = 0.5 + 0.5 * sin(th * 0.5 + st.c);
    float t = wide * 0.115 * st.m * st.thick * (0.42 + 0.8 * facing) * (0.5 + 0.5 * ok);
    t += (neck.z * 0.155 * st.m * st.thick - t) * nk;
    t *= 1.0 - 0.16 * ek;
    float tip = 74.0 * un;
    float lost = st.snap * (20.0 + 130.0 * st.long_) * un;
    if (loose < 0.5 && reach.y < 0.999) {
        float stop = end - 90.0 * un * st.long_;
        t *= ease(stop, stop - tip, s);
    }
    if (reach.x > 0.001) {
        float start = reach.x * len + 90.0 * un * st.long_ * reach.z;
        t *= mix(1.0, ease(start, start + tip, s), reach.z);
    }
    if (st.snap > 0.0) t *= mix(1.0, ease(end - lost, end - lost - 70.0 * un, s) * 0.8, st.snap);

    vec2 p = at.xy + at.zw * off;
    // the hand in the water: strands give way to it, and ring after it
    if (finger.z > 0.01) {
        float dx = (p.x - finger.x) / (58.0 * un);
        float c = 31.0 * un * finger.z * exp(-dx * dx);
        float rel = p.y - finger.y;
        float sgn = rel / (abs(rel) + 3.0 * un);
        p.y += (sqrt(rel * rel + c * c) - abs(rel)) * sgn;
        vec2 d = p - finger.xy;
        p.y += fine.z * exp(-dot(d, d) / (2.0 * 190.0 * 190.0 * un * un)) * (0.6 + 0.4 * st.m);
    }
    p.y += ringing(ring0, p, st.m) + ringing(ring1, p, st.m) + ringing(ring2, p, st.m);
    // the banks hold the water in
    if (curl < 0.5 && pull.z < 0.5 && fine.w < 0.5) {
        float q = (p.x - neck.x) / (p.x < neck.x ? banks.z : banks.w), aq = abs(q);
        float over = aq >= 1.0 ? -(aq - 1.0) * 1400.0 * un : belly(q) * fine.x;
        float lo = banks.x - fine.x + over + t * 0.7, hi = banks.y + fine.x - over - t * 0.7;
        float mid = (lo + hi) * 0.5, r = max(1.0, (hi - lo) * 0.5), z = (p.y - mid) / r, az = abs(z);
        if (az > 0.62) {
            float w = min(6.0, (az - 0.62) / 0.38), ew = exp(-2.0 * w);
            p.y = mid + (z < 0.0 ? -1.0 : 1.0) * r * (0.62 + 0.38 * (1.0 - ew) / (1.0 + ew));
        }
    }
    return vec3(p, t);
}

void main() {
    float column = floor(qt_MultiTexCoord0.x * (STRANDS * COLUMNS - 1.0) + 0.5);
    int i = int(floor(column / COLUMNS + 0.0001));
    float k = column - float(i) * COLUMNS;
    float cap = (k < 0.5 || k > COLUMNS - 1.5) ? 0.0 : 1.0;
    float q = clamp((k - 1.0) / (COLUMNS - 3.0), 0.0, 1.0);
    float v = qt_MultiTexCoord0.y * 2.0 - 1.0;

    Strand st;
    st.a = per(turns, i, 0);
    st.b = per(turns, i, 1);
    st.c = per(phases, i, 0);
    st.k = per(phases, i, 1);
    st.m = per(bodies, i, 0);
    st.slot = per(bodies, i, 1);
    st.glint = per(ends, i, 0);
    st.long_ = per(ends, i, 1);
    st.stray = per(torn, i, 0);
    st.snap = per(torn, i, 1);
    st.thick = per(live, i, 0);
    float tone = per(live, i, 1);

    float du = 0.35 / (COLUMNS - 3.0) * (reach.y - reach.x);
    float u = mix(reach.x, reach.y, q);
    vec3 here = lie(st, u), next = lie(st, u + du), last = lie(st, u - du);
    vec2 d = next.xy - last.xy;
    float l = max(length(d), 0.0001);
    vec2 n = vec2(-d.y, d.x) / l;
    float px = fine.y;
    float thin = here.z * swell.w + 0.75 * spring.w * (1.0 - swell.w);
    if (fine.w > 0.5) thin = st.thick > 0.5 ? 1.15 * spring.w : 0.0;  // a dry bed is one line of dots
    // a pixel of room on each side for the soft edge
    float h = thin > 0.02 ? thin + px : 0.0;
    vec2 p = here.xy + n * h * v * cap;

    vRun = vec4(u * motion.w / spring.w, v * h, thin, (reach.y - u) * motion.w);
    float move = motion.y, sn = vRun.x;
    vPhase = vec4(st.c - move * 0.34 * 0.0085, st.b - move * 0.42 * 0.0105,
                  st.glint, st.long_);
    vec3 own = tone < 0.5 ? tone0.rgb : tone < 1.5 ? tone1.rgb : tone < 2.5 ? tone2.rgb : tone3.rgb;
    vInk = own;
    vDark = tone < 0.5 ? tone1.rgb : tone < 1.5 ? tone2.rgb : tone3.rgb;
    vLight = tone < 1.5 ? tone0.rgb : tone < 2.5 ? tone1.rgb : tone2.rgb;
    gl_Position = qt_Matrix * vec4(p, 0.0, 1.0);
}
