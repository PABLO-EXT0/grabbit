#version 440
layout(location = 0) in vec4 qt_Vertex;
layout(location = 1) in vec2 qt_MultiTexCoord0;
layout(location = 0) out vec2 uv;
// It has a name because the fragment shaders' blocks are longer: OpenGL refuses to link two
// different blocks that end up with the same made-up one.
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
} place;
void main() {
    uv = qt_MultiTexCoord0;
    gl_Position = place.qt_Matrix * qt_Vertex;
}
