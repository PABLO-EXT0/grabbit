#version 440
// A spring: a disc of ink that swells with what it gives. When its site asked for a break it is
// capped, and a ring round it runs down.
layout(location = 0) in vec2 uv;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float clock;
    float beat;
    float rest;    // how much of the break is left, 0 to 1; 0 for none
    float radius;
    float extent;  // half the size of this square
    float unit;
    float px;
    vec4 full;
    vec4 pale;
    vec4 dark;
};
void main() {
    vec2 p = (uv - 0.5) * 2.0 * extent;
    float a = atan(p.y, p.x), l = length(p);
    float r = radius * (1.0 + beat * (0.012 * sin(a * 3.0 + clock * 2.6) + 0.010 * sin(a * 5.0 - clock * 3.7)));
    float disc = clamp((r - l) / px + 0.5, 0.0, 1.0);
    vec3 ink = rest > 0.0 ? pale.rgb : full.rgb;
    if (rest > 0.0) {
        float ring = clamp((3.0 * unit - abs(l - radius - 7.0 * unit)) / px + 0.5, 0.0, 1.0);
        float turn = fract(atan(p.x, -p.y) / 6.2831853 + 1.0);
        ring *= clamp((rest - turn) * 6.2831853 * l / px + 0.5, 0.0, 1.0);
        vec2 q = abs(p) - vec2(radius * 0.62 - 5.0 * unit, 0.0);
        float bar = clamp((5.0 * unit - length(max(q, 0.0))) / px + 0.5, 0.0, 1.0);
        ink = mix(ink, dark.rgb, bar);
        ink = mix(ink, full.rgb, ring);
        disc = max(disc, ring);
    }
    disc *= qt_Opacity;
    fragColor = vec4(ink * disc, disc);
}
