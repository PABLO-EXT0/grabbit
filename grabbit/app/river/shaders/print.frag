#version 440
// Lays the sheets, one stream on each, over one another as printing inks: by day they multiply,
// by night they are lit (screen).
layout(location = 0) in vec2 uv;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float night;
    vec4 ground;
    vec4 showA;  // how strongly sheets 0 to 3 print
    vec4 showB;  // and 4 to 7
};
layout(binding = 1) uniform sampler2D sheet0;
layout(binding = 2) uniform sampler2D sheet1;
layout(binding = 3) uniform sampler2D sheet2;
layout(binding = 4) uniform sampler2D sheet3;
layout(binding = 5) uniform sampler2D sheet4;
layout(binding = 6) uniform sampler2D sheet5;
layout(binding = 7) uniform sampler2D sheet6;
layout(binding = 8) uniform sampler2D sheet7;

void main() {
    vec4 s0 = texture(sheet0, uv) * showA.x;
    vec4 s1 = texture(sheet1, uv) * showA.y;
    vec4 s2 = texture(sheet2, uv) * showA.z;
    vec4 s3 = texture(sheet3, uv) * showA.w;
    vec4 s4 = texture(sheet4, uv) * showB.x;
    vec4 s5 = texture(sheet5, uv) * showB.y;
    vec4 s6 = texture(sheet6, uv) * showB.z;
    vec4 s7 = texture(sheet7, uv) * showB.w;
    vec3 day = (1.0 - s0.a + s0.rgb) * (1.0 - s1.a + s1.rgb) * (1.0 - s2.a + s2.rgb)
        * (1.0 - s3.a + s3.rgb) * (1.0 - s4.a + s4.rgb) * (1.0 - s5.a + s5.rgb)
        * (1.0 - s6.a + s6.rgb) * (1.0 - s7.a + s7.rgb) * ground.rgb;
    vec3 lit = (1.0 - s0.rgb) * (1.0 - s1.rgb) * (1.0 - s2.rgb) * (1.0 - s3.rgb)
        * (1.0 - s4.rgb) * (1.0 - s5.rgb) * (1.0 - s6.rgb) * (1.0 - s7.rgb);
    float cover = (1.0 - s0.a) * (1.0 - s1.a) * (1.0 - s2.a) * (1.0 - s3.a)
        * (1.0 - s4.a) * (1.0 - s5.a) * (1.0 - s6.a) * (1.0 - s7.a);
    vec3 dark = 1.0 - lit * (1.0 - ground.rgb * cover);
    fragColor = vec4(mix(day, dark, night), 1.0);
}
