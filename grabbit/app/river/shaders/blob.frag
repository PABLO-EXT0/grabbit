#version 440
// A pool of ink that holds something. Its rim is alive: it wells up out of a point and gives way.
layout(location = 0) in vec2 uv;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float clock;
    float grown;  // 0 a point, 1 whole
    float px;
    vec4 size;    // width, height, margin, how much the rim moves
    vec4 from;    // where it wells up, x and y
    vec4 ink;
};
void main() {
    vec2 whole = size.xy - 2.0 * size.z, p = uv * size.xy;
    float g = clamp(grown, 0.0, 1.15);
    vec2 middle = mix(from.xy, size.xy * 0.5, min(1.0, g)), half_ = max(whole * 0.5 * g, vec2(1.0));
    vec2 q = p - middle;
    float a = atan(q.y / half_.y, q.x / half_.x);
    float rim = size.w * (1.6 * sin(a * 6.0 + clock * 1.1) + 1.2 * sin(a * 9.0 - clock * 1.7)
                          + 1.5 * sin(a * 3.0 + clock * 0.7)) + (1.0 - min(1.0, g)) * 14.0 * sin(a * 5.0 + 1.7);
    // a superellipse, close to a rectangle with very round corners
    vec2 n = abs(q) / half_;
    float k = 5.4, l = pow(pow(n.x, k) + pow(n.y, k), 1.0 / k);
    vec2 grad = pow(n, vec2(k - 1.0)) / half_ * pow(max(l, 0.0001), 1.0 - k);
    float d = (l - 1.0) / max(length(grad), 0.00001) - rim;
    float c = clamp(0.5 - d / px, 0.0, 1.0) * qt_Opacity;
    fragColor = vec4(ink.rgb * c, c);
}
