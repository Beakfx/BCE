//*****************************************************************************/
//
// Filename: BCE_AlphaGen.glsl
//
// Beak f(x), 2026
//
// Matchbox shader: BCE LTX AlphaGen carrier / passthrough (Front only)

#version 126

uniform sampler2D input1;

uniform float adsk_result_w;
uniform float adsk_result_h;

void main() {
    vec2 uv = gl_FragCoord.xy / vec2(adsk_result_w, adsk_result_h);

    vec4 front = texture2D(input1, uv);

    gl_FragColor = vec4(front.rgb, 1.0);
}
