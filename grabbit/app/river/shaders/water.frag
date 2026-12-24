#version 440
// One strand: a flat ink with a dark and a lit side that slide along with the current, fine light
// lines, and glints that run with the download's real speed.
layout(location = 0) in vec4 vRun;
layout(location = 1) in vec4 vPhase;
layout(location = 2) in vec3 vInk;
layout(location = 3) in vec3 vDark;
layout(location = 4) in vec3 vLight;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    mat4 turns;
    mat4 phases;
    mat4 bodies;
    mat4 ends;
    mat4 torn;
    mat4 live;
    vec4 spring;
    vec4 neck;
    vec4 mouth;
    vec4 body;
    vec4 reach;
    vec4 motion;
    vec4 swell;
    vec4 banks;
    vec4 fine;
    vec4 finger;
    vec4 pull;
    vec4 ring0;
    vec4 ring1;
    vec4 ring2;
    vec4 pencil;
    vec4 tone0;
    vec4 tone1;
    vec4 tone2;
    vec4 tone3;
};

float line(float d, float at, float h, float halfWidth, float px) {
    return clamp((halfWidth - abs(d - at * h)) / px + 0.5, 0.0, 1.0);
}

float dash(float x, float from, float to, float d, float r, float px) {
    float along = max(max(from - x, x - to), 0.0) * spring.w;
    return clamp((r - length(vec2(along, d))) / px + 0.5, 0.0, 1.0);
}

void main() {
    float s = vRun.x, d = vRun.y, h = vRun.z, px = fine.y, un = spring.w;
    float wet = swell.w;
    if (fine.w > 0.5) {  // a dry bed: a line of dots
        float dot_ = clamp((1.15 * un - length(vec2((mod(s, 9.0) - 4.5) * un, d))) / px + 0.5, 0.0, 1.0);
        fragColor = vec4(pencil.rgb * dot_, dot_) * qt_Opacity;
        return;
    }
    float body_ = clamp((h - abs(d)) / px + 0.5, 0.0, 1.0) * min(1.0, h / (0.5 * px));
    if (body_ <= 0.003) discard;
    vec3 ink = vInk;
    float v = d / max(h, 0.001);
    float rich = smoothstep(1.1, 1.7, h / un);
    float f1 = 0.25 + 0.55 * sin(vPhase.x + s * 0.0085);
    float f2 = -0.7 + 0.3 * sin(vPhase.y + s * 0.0105);
    float soft = px / max(h, 0.5);
    ink = mix(ink, vDark, 0.8 * rich * clamp((v - f1) / soft + 0.5, 0.0, 1.0));
    ink = mix(ink, vLight, 0.8 * rich * clamp((f2 - v) / soft + 0.5, 0.0, 1.0));
    if (reach.w > 0.5 && body.w > 0.02)  // a clean cut shows the deep ink inside
        ink = mix(ink, tone3.rgb, clamp((3.0 * un - vRun.w) / px + 0.5, 0.0, 1.0) * min(1.0, body.w * 1.5));
    float lit = 0.0, turn = motion.x, o = vPhase.z;
    float half_ = 0.45 * max(0.8, un);
    float show = smoothstep(1.5, 2.1, h / un);
    float w = 0.17;
    lit = max(lit, line(d, -0.5 + w * sin(o * 3.0 + s * 0.0052 - turn * 0.9 - 2.5), h, half_, px));
    lit = max(lit, line(d, 0.5 + w * sin(o * 3.0 + s * 0.0052 - turn * 0.9 + 2.5), h, half_, px));
    lit = max(lit, line(d, 0.1 + w * sin(o * 3.0 + s * 0.0052 - turn * 0.9 + 0.5), h, half_, px)
                       * smoothstep(3.8, 4.6, h / un));
    lit *= 0.6 * show;
    float g = smoothstep(2.6, 3.4, h / un);
    if (g > 0.0) {
        float gf = -0.2 + 0.36 * sin(o * 5.0);
        float at = gf + 0.12 * sin(o * 3.0 + s * 0.0052 - turn * 0.9 + gf * 5.0);
        float x = mod(s - motion.y * (0.94 + 0.12 * vPhase.w) - o * 110.0, 689.0);
        float r = min(1.35, 0.45 + h / un * 0.06) * un, y = d - at * h;
        float glint = dash(x, 0.0, 24.0, y, r, px);
        glint = max(glint, dash(x, 174.0, 181.0, y, r, px));
        glint = max(glint, dash(x, 389.0, 429.0, y, r, px));
        glint = max(glint, dash(x, 689.0, 713.0, y, r, px));
        lit = max(lit, 0.95 * g * glint);
    }
    ink = mix(ink, vec3(1.0), lit);
    float a = 0.92 * body_;
    ink = mix(pencil.rgb, ink, wet);
    a = mix(0.62 * body_, a, wet);
    fragColor = vec4(ink * a, a) * qt_Opacity;
}
