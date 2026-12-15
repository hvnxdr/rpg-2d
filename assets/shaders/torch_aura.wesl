// Custom Bevy 0.20 2D Flickering Torch / Bonfire / Boss Brazier Atmospheric Glow Shader
// Uses GPU view_bindings::globals.time directly -> ZERO per-frame CPU work or GPU buffer rebuilds!
import bevy_sprite_render::mesh2d::vertex_output::VertexOutput;
import bevy_sprite_render::mesh2d::view_bindings::globals;

struct TorchAuraUniform {
    color: vec4<f32>,
    params: vec4<f32>, // x = unused, y = flicker_phase, z = intensity, w = unused
};

@group(2) @binding(0) var<uniform> material: TorchAuraUniform;

@fragment
fn fragment(in: VertexOutput) -> @location(0) vec4<f32> {
    let centered = (in.uv - vec2<f32>(0.5, 0.5)) * 2.0;
    let dist = length(centered);
    if dist >= 1.0 {
        discard;
    }

    let t = globals.time;
    let phase = material.params.y;
    let intensity = material.params.z;

    // Organic dual-frequency firelight flicker
    let flicker = 0.90
        + 0.06 * sin(t * 7.3 + phase)
        + 0.04 * sin(t * 17.1 + phase * 2.3);

    let falloff = pow(1.0 - dist, 2.35);
    let core = pow(max(0.0, 1.0 - dist * 2.2), 2.5) * 0.45;
    let alpha = clamp((falloff + core) * material.color.a * flicker, 0.0, 1.0);
    if alpha < 0.005 {
        discard;
    }

    let warm_core = mix(material.color.rgb, vec3<f32>(1.0, 0.90, 0.68), core);
    return vec4<f32>(warm_core * intensity * flicker, alpha);
}
