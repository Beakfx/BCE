//*****************************************************************************/
//
// Filename: BCE_CleanMask.glsl
//
// Beak f(x), 2026
//
// Matchbox shader: BCE LTX CleanMasked carrier: Front RGB, Matte into alpha

#version 126

uniform sampler2D input1;
uniform sampler2D input2;  // Matte: becomes the alpha BCE writes with the plate
uniform sampler2D input3;  // Clean Frame: read by BCE, not drawn

uniform float adsk_result_w;
uniform float adsk_result_h;

void main() {
    vec2 uv = gl_FragCoord.xy / vec2(adsk_result_w, adsk_result_h);

    vec4 front = texture2D(input1, uv);
    vec4 matte = texture2D(input2, uv);

    gl_FragColor = vec4(front.rgb, matte.r);
}
