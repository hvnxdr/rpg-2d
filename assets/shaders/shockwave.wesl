// Custom Bevy 0.20 2D Shockwave Ring Shader (Parries, Bell Tolls, Boss Molten Slams)
import bevy_sprite_render::mesh2d::vertex_output::VertexOutput;

struct ShockwaveUniform {
    color: vec4<f32>,
    params: vec4<f32>, // x = progress (0..1), y = ring_thickness, z = glow_boost, w = time
};

@group(2) @binding(0) var<uniform> material: ShockwaveUniform;

@fragment
fn fragment(in: VertexOutput) -> @location(0) vec4<f32> {
    let centered = (in.uv - vec2<f32>(0.5, 0.5)) * 2.0;
    let dist = length(centered);
    if dist > 1.0 {
        discard;
    }

    let progress = clamp(material.params.x, 0.0, 1.0);
    let thickness = max(material.params.y, 0.03);
    let glow_boost = material.params.z;

    let radius = mix(0.12, 0.96, progress);
    let ring_dist = abs(dist - radius);
    let ring = smoothstep(thickness, 0.0, ring_dist);
    let inner_halo = smoothstep(thickness * 2.8, 0.0, abs(dist - (radius - thickness * 0.6))) * 0.45;

    // Subtle angular fire/energy flicker
    let angle = atan2(centered.y, centered.x);
    let ripple = 0.85 + 0.15 * sin(angle * 12.0 + material.params.w * 14.0);

    let fade = (1.0 - progress) * (1.0 - progress * 0.35);
    let alpha = clamp((ring + inner_halo) * fade * ripple, 0.0, 1.0) * material.color.a;
    if alpha < 0.01 {
        discard;
    }

    let core = smoothstep(thickness * 0.45, 0.0, ring_dist);
    let rgb = mix(material.color.rgb, vec3<f32>(1.0, 0.96, 0.84), core * 0.65) * glow_boost;
    return vec4<f32>(rgb, alpha);
}
