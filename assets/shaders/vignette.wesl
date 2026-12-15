// Atmospheric Dark Souls Cathedral Vignette + Low-HP Crimson Pulse + Boss Cinder Haze
import bevy_sprite_render::mesh2d::vertex_output::VertexOutput;

struct VignetteUniform {
    params: vec4<f32>, // x = time, y = low_hp_intensity (0..1), z = cinder_heat (0..1), w = base_darkness
};

@group(2) @binding(0) var<uniform> material: VignetteUniform;

@fragment
fn fragment(in: VertexOutput) -> @location(0) vec4<f32> {
    let centered = (in.uv - vec2<f32>(0.5, 0.5)) * 2.0;
    let dist = length(centered * vec2<f32>(0.88, 1.05));

    let edge = smoothstep(0.55, 1.38, dist);
    let base_alpha = edge * material.params.w;

    // Subtle heartbeat crimson pulse when player HP is critical
    let pulse = 0.55 + 0.45 * sin(material.params.x * 5.2);
    let low_hp = material.params.y * pulse * smoothstep(0.62, 1.32, dist);

    // Subtle warm cinder glow along lower rim during Vaelor Phase 2
    let bottom_band = smoothstep(0.55, 1.0, in.uv.y) * material.params.z * 0.24;

    let dark_col = vec3<f32>(0.02, 0.018, 0.035);
    let blood_col = vec3<f32>(0.52, 0.04, 0.06);
    let cinder_col = vec3<f32>(0.95, 0.34, 0.08);

    var rgb = mix(dark_col, blood_col, clamp(low_hp * 1.4, 0.0, 1.0));
    rgb = mix(rgb, cinder_col, clamp(bottom_band * 1.5, 0.0, 0.55));
    let alpha = clamp(base_alpha + low_hp * 0.36 + bottom_band * 0.45, 0.0, 0.82);

    return vec4<f32>(rgb, alpha);
}
