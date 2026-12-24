#version 440
// A file as a vessel: its picture fills with colour from below, with a waterline that ripples and
// tips. Above the line the picture is only a pale print in the site's ink. Looked at closely, each
// of the file's parts fills a column of its own, as its connection brings it.
layout(location = 0) in vec2 uv;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float clock;
    float level;
    float flow;
    float split;    // 0: one waterline, 1: a column for each part
    float columns;  // how many parts there are
    float night;
    float px;       // a device pixel
    vec4 size;      // width, height, unit, 1 = its picture is there
    vec4 splash;    // where, how strong, how long ago, how far it tips
    mat4 froms;     // where each part starts, 0 to 1 of the file
    mat4 fills;     // how full it is
    vec4 ground;
    vec4 tone0;
    vec4 tone1;
    vec4 tone2;
};
layout(binding = 1) uniform sampler2D picture;

float wave(float f, float shift, float amp) {
    float un = size.z, a = amp * un * (0.7 + flow * 2.1) * (0.35 + 0.65 * min(1.0, flow * 4.0));
    float y = a * (sin(f * 9.0 - clock * 3.1 + shift) + 0.5 * sin(f * 17.0 + clock * 2.3 + shift * 2.0));
    float t = splash.z, far = abs(f - splash.x);
    y += splash.y * un * sin(t * 13.0 - far * 9.0) * exp(-t * 2.2 - far * 1.6) * step(far * 0.6, t);
    return y + splash.w * un * (f - 0.5) * 9.0;
}

float inside(vec2 p) {
    vec2 q = abs(p - size.xy * 0.5) - size.xy * 0.5;
    float r = p.y > size.y * 0.5 ? min(22.0 * size.z, size.y * 0.19) : 3.0 * size.z;
    q += r;
    float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
    return clamp(0.5 - d / px, 0.0, 1.0);
}

void main() {
    float un = size.z, f = uv.x, h = size.y, y = uv.y * h;
    vec3 full = mix(tone2.rgb, texture(picture, uv).rgb, size.w);
    float grey = dot(full, vec3(0.30, 0.59, 0.11));
    vec3 day = mix(1.0 - (1.0 - grey) * (1.0 - tone1.rgb), vec3(1.0), 0.5);
    vec3 dark = mix(grey * tone1.rgb, ground.rgb, 0.58);
    vec3 pale = mix(day, dark, night);

    float here = level, from = 0.0, to = 1.0;
    if (split > 0.01) {
        for (int c = 0; c < 4; c++) {
            for (int r = 0; r < 4; r++) {
                float i = float(r * 4 + c);
                if (i < columns && f >= froms[c][r]) {
                    from = froms[c][r];
                    here = fills[c][r];
                }
                if (i < columns && froms[c][r] > f) to = min(to, froms[c][r]);
            }
        }
        here = mix(level, here, split);
    }
    float still = here > 0.996 ? 0.0 : 1.0;
    float amp = split > 0.01 ? 0.6 : 1.0;
    float line = h * (1.0 - here) + wave(f, 0.0, amp) * still - (1.0 - still) * 8.0 * un;
    float back = h * (1.0 - here) - 3.4 * un + wave(f, 2.1, 1.3 * amp) * still - (1.0 - still) * 8.0 * un;
    float wet = here > 0.002 ? 1.0 : 0.0;
    vec3 ink = pale;
    ink = mix(ink, tone1.rgb, 0.85 * wet * clamp((y - back) / px + 0.5, 0.0, 1.0));
    ink = mix(ink, full, wet * clamp((y - line) / px + 0.5, 0.0, 1.0));
    ink = mix(ink, tone2.rgb, wet * still * clamp((1.3 * un - abs(y - line)) / px + 0.5, 0.0, 1.0));
    if (split > 0.01 && columns > 1.5) {
        float seam = min(from > 0.001 ? (f - from) * size.x : 1e4, to < 0.999 ? (to - f) * size.x : 1e4);
        ink = mix(ink, ground.rgb, split * clamp((1.0 * un - seam) / px + 0.5, 0.0, 1.0));
    }
    float a = inside(vec2(uv.x * size.x, y)) * qt_Opacity;
    fragColor = vec4(ink * a, a);
}
