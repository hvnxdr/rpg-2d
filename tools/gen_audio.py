#!/usr/bin/env python3
"""Procedural dark-fantasy audio generator for Ashes of the Sunken Cathedral.

Synthesizes all 28 WAV assets listed in docs/ASSET_MANIFEST.md Section 6 into
assets/audio/ using NumPy and Python's stdlib ``wave`` module (44.1 kHz,
16-bit PCM mono/stereo, peak-normalized below 0.90 with smooth edge fades).

Usage:
    python3 tools/gen_audio.py            # synthesize everything + verify
    python3 tools/gen_audio.py --verify   # verify existing WAV files only
"""
from __future__ import annotations

import argparse
import sys
import wave
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets" / "audio"
SFX_PEAK = 0.88

# ---------------------------------------------------------------------------
# Partial tables for metallic / bell timbres (inharmonic ratios)
# ---------------------------------------------------------------------------
STEEL_RATIOS = [1.0, 1.59, 2.14, 2.71, 3.42, 4.21, 5.13, 6.37]
STEEL_AMPS = [1.0, 0.62, 0.48, 0.36, 0.27, 0.20, 0.14, 0.09]
STEEL_DECAYS = [0.26, 0.20, 0.16, 0.13, 0.10, 0.08, 0.06, 0.045]

IRON_RATIOS = [1.0, 1.28, 1.86, 2.34, 2.92, 3.67, 4.45, 5.38, 6.24]
IRON_AMPS = [1.0, 0.72, 0.58, 0.46, 0.36, 0.28, 0.20, 0.14, 0.10]
IRON_DECAYS = [0.30, 0.24, 0.19, 0.15, 0.12, 0.095, 0.075, 0.055, 0.04]

BRONZE_RATIOS = [0.5, 1.0, 1.2, 1.5, 2.0, 2.51, 2.66, 3.01, 4.17, 5.43, 6.8, 8.2]
BRONZE_AMPS = [0.55, 1.0, 0.62, 0.32, 0.78, 0.36, 0.28, 0.24, 0.18, 0.12, 0.08, 0.05]
BRONZE_DECAYS = [2.6, 2.1, 1.5, 1.1, 1.0, 0.65, 0.55, 0.45, 0.30, 0.22, 0.16, 0.12]


# ---------------------------------------------------------------------------
# Core DSP helpers
# ---------------------------------------------------------------------------
def n_samples(dur: float) -> int:
    return max(1, int(round(dur * SR)))


def t_array(dur: float) -> np.ndarray:
    return np.arange(n_samples(dur), dtype=np.float64) / SR


def fft_filter(x: np.ndarray, low: float | None = None, high: float | None = None, order: int = 4) -> np.ndarray:
    """Zero-phase Butterworth-like magnitude filter applied in the frequency domain."""
    n = x.shape[-1]
    spec = np.fft.rfft(x, axis=-1)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    mag = np.ones_like(freqs)
    if low is not None and low > 0:
        mag *= 1.0 / np.sqrt(1.0 + (low / np.maximum(freqs, 1e-6)) ** (2 * order))
    if high is not None and high < SR / 2:
        mag *= 1.0 / np.sqrt(1.0 + (freqs / high) ** (2 * order))
    return np.fft.irfft(spec * mag, n=n, axis=-1)


def filtered_noise(n: int, low: float | None, high: float | None, seed: int, order: int = 3) -> np.ndarray:
    """Unit-RMS band-limited white noise."""
    x = np.random.default_rng(seed).standard_normal(n)
    x = fft_filter(x, low, high, order)
    return x / (np.std(x) + 1e-12)


def pink_noise(n: int, seed: int) -> np.ndarray:
    x = np.random.default_rng(seed).standard_normal(n)
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    spec *= 1.0 / np.sqrt(np.maximum(freqs, 20.0))
    spec[0] = 0.0
    y = np.fft.irfft(spec, n=n)
    return y / (np.std(y) + 1e-12)


def saturate(x: np.ndarray, drive: float = 2.0) -> np.ndarray:
    return np.tanh(drive * x) / np.tanh(drive)


def swell_env(t: np.ndarray, t_start: float, t_peak: float, t_end: float, power_in: float = 1.5, power_out: float = 1.5) -> np.ndarray:
    """Smooth C1 sin/cos swell envelope (zero at start and end)."""
    env = np.zeros_like(t)
    up = (t >= t_start) & (t <= t_peak)
    if t_peak > t_start:
        u = (t[up] - t_start) / (t_peak - t_start)
        env[up] = np.sin(0.5 * np.pi * u) ** (2.0 * power_in)
    down = (t > t_peak) & (t <= t_end)
    if t_end > t_peak:
        d = (t[down] - t_peak) / (t_end - t_peak)
        env[down] = np.cos(0.5 * np.pi * d) ** (2.0 * power_out)
    return env


def env_rise_hold_decay(t: np.ndarray, rise: float, hold_until: float, tau: float, delay: float = 0.0) -> np.ndarray:
    """Smooth rise to 1, hold, then exponential decay."""
    u = np.clip((t - delay) / max(rise, 1e-5), 0.0, 1.0)
    rise_curve = u * u * (3.0 - 2.0 * u)
    after = t - delay - rise - max(0.0, hold_until - rise)
    decay = np.where(t - delay > hold_until, np.exp(-np.maximum(t - delay - hold_until, 0.0) / tau), 1.0)
    return rise_curve * decay


def glide(f0: float, f1: float, t: np.ndarray, dur: float, curve: float = 1.0) -> np.ndarray:
    u = np.clip(t / max(dur, 1e-6), 0.0, 1.0) ** curve
    return f0 * (f1 / f0) ** u


def noise_burst(dur: float, low: float | None, high: float | None, decay: float, attack: float = 0.001,
                seed: int = 0, gain: float = 1.0, order: int = 3) -> np.ndarray:
    n = n_samples(dur)
    t = np.arange(n) / SR
    x = filtered_noise(n, low, high, seed, order)
    env = (1.0 - np.exp(-t / attack)) * np.exp(-t / decay)
    return x * env * gain


def noise_swell(dur: float, low: float | None, high: float | None, t_start: float, t_peak: float, t_end: float,
                gain: float = 1.0, seed: int = 0, power_in: float = 1.6, power_out: float = 1.6, order: int = 3) -> np.ndarray:
    n = n_samples(dur)
    t = np.arange(n) / SR
    x = filtered_noise(n, low, high, seed, order)
    return x * swell_env(t, t_start, t_peak, t_end, power_in, power_out) * gain


def sub_thump(dur: float, f_start: float, f_end: float, decay: float, attack: float = 0.002,
              sweep_rate: float = 10.0, drive: float = 1.0, gain: float = 1.0, phase: float = 0.0) -> np.ndarray:
    t = t_array(dur)
    f = f_end + (f_start - f_end) * np.exp(-t * sweep_rate)
    ph = 2.0 * np.pi * np.cumsum(f) / SR + phase
    sig = np.sin(ph)
    if drive > 1.0:
        sig = np.tanh(sig * drive) / np.tanh(drive)
    env = (1.0 - np.exp(-t / attack)) * np.exp(-t / decay)
    return sig * env * gain


def fm_bell(freq: float, dur: float, decay: float, attack: float = 0.002, index: float = 3.0,
            mod_ratio: float = 1.41, mod_decay: float = 0.05, beat_hz: float = 0.0, gain: float = 1.0) -> np.ndarray:
    """Bright inharmonic FM bell with optional slightly detuned twin for beating."""
    t = t_array(dur)
    mod = index * np.exp(-t / mod_decay) * np.sin(2.0 * np.pi * freq * mod_ratio * t)
    carrier = np.sin(2.0 * np.pi * freq * t + mod)
    if beat_hz > 0:
        mod2 = index * 0.85 * np.exp(-t / (mod_decay * 1.1)) * np.sin(2.0 * np.pi * (freq * 1.0035) * mod_ratio * t + 0.7)
        carrier = 0.55 * carrier + 0.45 * np.sin(2.0 * np.pi * (freq + beat_hz) * t + mod2)
    env = (1.0 - np.exp(-t / attack)) * (0.72 * np.exp(-t / decay) + 0.28 * np.exp(-t / (decay * 0.42)))
    return gain * carrier * env


def metal_tones(freq: float, dur: float, ratios: list[float], amps: list[float], decays: list[float],
                attack: float = 0.0008, beat_hz: float = 0.0, fm_index: float = 0.0, fm_ratio: float = 1.41,
                fm_decay: float = 0.03, seed: int = 0, jitter: float = 0.001, decay_scale: float = 1.0,
                gain: float = 1.0, bright_env: float = 0.0) -> np.ndarray:
    """Additive inharmonic metallic strike with optional FM bite and beating twin partials."""
    t = t_array(dur)
    rng = np.random.default_rng(seed)
    out = np.zeros_like(t)
    mod_env = fm_index * np.exp(-t / fm_decay) if fm_index > 0 else None
    for k, (r, a, d) in enumerate(zip(ratios, amps, decays)):
        f = freq * r * (1.0 + rng.uniform(-jitter, jitter))
        phase_off = rng.uniform(0.0, 2.0 * np.pi)
        fm = mod_env * np.sin(2.0 * np.pi * f * fm_ratio * t + 0.3 * k) if mod_env is not None else 0.0
        env = (1.0 - np.exp(-t / attack)) * np.exp(-t / (d * decay_scale))
        if bright_env > 0:
            env = env * (1.0 - bright_env + bright_env * np.exp(-t / (d * decay_scale * 0.3)))
        sig = np.sin(2.0 * np.pi * f * t + phase_off + fm)
        if beat_hz > 0:
            sig = 0.62 * sig + 0.38 * np.sin(2.0 * np.pi * (f + beat_hz * (1.0 + 0.25 * k)) * t + phase_off * 1.7 + 0.15 * k + fm * 0.8)
        out += a * env * sig
    return out * gain


def add_mono(buf: np.ndarray, sig: np.ndarray, t: float = 0.0, gain: float = 1.0) -> None:
    s = int(round(t * SR))
    n = buf.shape[-1]
    if s >= n:
        return
    if s < 0:
        sig = sig[-s:]
        s = 0
    e = min(n, s + len(sig))
    if e > s:
        buf[..., s:e] += sig[: e - s] * gain


def add_centered(buf: np.ndarray, sig: np.ndarray, t: float = 0.0, gain: float = 1.0) -> None:
    if buf.ndim == 1:
        add_mono(buf, sig, t, gain)
        return
    s = int(round(t * SR))
    n = buf.shape[1]
    if s >= n:
        return
    e = min(n, s + len(sig))
    if e > s:
        buf[:, s:e] += sig[: e - s] * gain


def add_pan(buf: np.ndarray, sig: np.ndarray, t: float = 0.0, pan: float = 0.0, gain: float = 1.0) -> None:
    ang = (np.clip(pan, -1.0, 1.0) + 1.0) * 0.25 * np.pi
    gl, gr = np.cos(ang) * gain, np.sin(ang) * gain
    s = int(round(t * SR))
    n = buf.shape[1]
    if s >= n:
        return
    e = min(n, s + len(sig))
    if e > s:
        buf[0, s:e] += sig[: e - s] * gl
        buf[1, s:e] += sig[: e - s] * gr


def add_pan_wrapped(buf: np.ndarray, sig: np.ndarray, t: float, pan: float = 0.0, gain: float = 1.0) -> None:
    """Add a mono signal into a stereo buffer with modulo wrap-around (for exact loops)."""
    n = buf.shape[1]
    ang = (np.clip(pan, -1.0, 1.0) + 1.0) * 0.25 * np.pi
    gl, gr = np.cos(ang) * gain, np.sin(ang) * gain
    s0 = int(round(t * SR)) % n
    pos, length = 0, len(sig)
    while pos < length:
        s = (s0 + pos) % n
        chunk = min(length - pos, n - s)
        buf[0, s:s + chunk] += sig[pos:pos + chunk] * gl
        buf[1, s:s + chunk] += sig[pos:pos + chunk] * gr
        pos += chunk


# ---------------------------------------------------------------------------
# Reverb (Schroeder: 4 parallel feedback combs + 2 series allpasses)
# ---------------------------------------------------------------------------
def _comb_feedback(x: np.ndarray, d: int, g: float) -> np.ndarray:
    y = x.copy()
    n = len(x)
    for s in range(d, n, d):
        e = min(s + d, n)
        y[s:e] += g * y[s - d:s - d + (e - s)]
    return y


def _allpass_filter(x: np.ndarray, d: int, g: float) -> np.ndarray:
    # y[n] = -g*x[n] + x[n-d] + g*y[n-d]
    n = len(x)
    y = np.zeros(n)
    for s in range(0, n, d):
        e = min(s + d, n)
        seg = -g * x[s:e]
        if s >= d:
            seg = seg + x[s - d:s - d + (e - s)] + g * y[s - d:s - d + (e - s)]
        y[s:e] = seg
    return y


def reverb(x: np.ndarray, rt60: float = 1.5, wet: float = 0.3, dry: float = 1.0, size: float = 1.0,
           damp_hz: float = 6500.0, predelay_ms: float = 8.0, tail_s: float = 0.0, seed: int = 0) -> np.ndarray:
    """Mono Schroeder reverb with RMS-matched wet signal; optionally extends with tail_s."""
    x = np.asarray(x, dtype=np.float64)
    tail = int(round(tail_s * SR))
    n_out = len(x) + tail
    rng = np.random.default_rng(seed)
    pre = min(int(round(predelay_ms * 1e-3 * SR)), max(0, n_out - 1))
    xin = np.zeros(n_out)
    xin[pre:pre + len(x)] = x[: n_out - pre]

    wet_sig = np.zeros(n_out)
    for base in (0.0297, 0.0371, 0.0411, 0.0437):
        d = max(1, int(round(base * size * (1.0 + rng.uniform(-0.04, 0.04)) * SR)))
        g = 10.0 ** (-3.0 * d / (max(rt60, 0.05) * SR))
        wet_sig += _comb_feedback(xin, d, g) * 0.25
    for base, g in ((0.0050, 0.7), (0.0017, 0.7)):
        d = max(1, int(round(base * size * SR)))
        wet_sig = _allpass_filter(wet_sig, d, g)
    if damp_hz:
        wet_sig = fft_filter(wet_sig, None, damp_hz, order=2)

    rms_dry = np.sqrt(np.mean(x ** 2)) + 1e-12
    rms_wet = np.sqrt(np.mean(wet_sig[pre:pre + len(x)] ** 2)) + 1e-12
    wet_sig *= rms_dry / rms_wet

    xpad = np.zeros(n_out)
    xpad[: len(x)] = x
    return dry * xpad + wet * wet_sig


def stereo_reverb(x: np.ndarray, rt60: float = 1.5, wet: float = 0.3, dry: float = 1.0, size: float = 1.0,
                  damp_hz: float = 6500.0, predelay_ms: float = 8.0, tail_s: float = 0.0, seed: int = 0) -> np.ndarray:
    """Mono dry signal with decorrelated stereo reverb -> shape (2, n)."""
    left = reverb(x, rt60, wet, dry, size, damp_hz, predelay_ms, tail_s, seed)
    right = reverb(x, rt60, wet, dry, size * 1.035, damp_hz * 0.94, predelay_ms * 1.2 + 0.3, tail_s, seed + 211)
    return np.stack([left, right])


def stereo_reverb_stereo(x: np.ndarray, rt60: float = 1.5, wet: float = 0.3, dry: float = 1.0, size: float = 1.0,
                         damp_hz: float = 6500.0, predelay_ms: float = 8.0, tail_s: float = 0.0, seed: int = 0) -> np.ndarray:
    """Reverb an existing stereo signal channel-by-channel with decorrelated seeds; optionally extends a tail."""
    left = reverb(x[0], rt60, wet, dry, size, damp_hz, predelay_ms, tail_s, seed)
    right = reverb(x[1], rt60, wet, dry, size * 1.035, damp_hz * 0.94, predelay_ms * 1.2 + 0.3, tail_s, seed + 211)
    return np.stack([left, right])


# ---------------------------------------------------------------------------
# Loop + output helpers
# ---------------------------------------------------------------------------
def loop_crossfade(gen: np.ndarray, loop_s: float, xfade_s: float = 0.6, equal_power: bool = True) -> np.ndarray:
    """Fold the extra tail [L, L+X) back over [0, X) with a smooth crossfade.

    ``gen`` must be at least L + X long. Equal-power (sin/cos) is used for
    uncorrelated material; linear is used for already-periodic material.
    """
    L = int(round(loop_s * SR))
    X = int(round(xfade_s * SR))
    if gen.shape[-1] < L + X:
        raise ValueError("generator buffer shorter than loop + crossfade")
    u = np.linspace(0.0, 1.0, X, endpoint=False)
    if equal_power:
        fi, fo = np.sin(0.5 * np.pi * u), np.cos(0.5 * np.pi * u)
    else:
        fi, fo = u, 1.0 - u
    out = gen[..., :L].copy()
    out[..., :X] = gen[..., :X] * fi + gen[..., L:L + X] * fo
    return out


def apply_fades(x: np.ndarray, fade_in: float, fade_out: float) -> np.ndarray:
    y = np.array(x, dtype=np.float64, copy=True)
    n = y.shape[-1]
    ni = min(int(round(fade_in * SR)), n // 2)
    no = min(int(round(fade_out * SR)), n - ni)
    if ni > 0:
        curve = np.sin(0.5 * np.pi * np.linspace(0.0, 1.0, ni)) ** 2
        y[..., :ni] *= curve
    if no > 0:
        curve = np.cos(0.5 * np.pi * np.linspace(0.0, 1.0, no)) ** 2
        y[..., -no:] *= curve
    return y


def write_wav(path: Path, x: np.ndarray) -> None:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        channels = 1
        interleaved = x
    else:
        channels = x.shape[0]
        interleaved = x.T.reshape(-1)
    pcm = np.clip(np.round(interleaved * 32767.0), -32768, 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def finalize(x: np.ndarray, filename: str, peak: float = SFX_PEAK, fade_in: float = 0.003,
             fade_out: float = 0.05, loop: bool = False) -> None:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x - np.mean(x)
    else:
        x = x - np.mean(x, axis=1, keepdims=True)
    if not loop:
        x = apply_fades(x, fade_in, fade_out)
    m = np.max(np.abs(x))
    if m < 1e-9:
        raise ValueError(f"{filename}: silent output")
    x = x * (peak / m)
    write_wav(OUT_DIR / filename, x)
    ch = 1 if x.ndim == 1 else x.shape[0]
    print(f"  {filename:<24} {x.shape[-1] / SR:5.2f}s  ch={ch}  peak={peak:.2f}")


# ===========================================================================
# COMBAT
# ===========================================================================
def make_sword_swing_1() -> None:
    dur = 0.34
    t = t_array(dur)
    sig = np.zeros_like(t)
    sig += noise_swell(dur, 120, 380, 0.0, 0.085, 0.24, gain=0.42, seed=1011, power_in=1.8, power_out=1.6)
    sig += noise_swell(dur, 350, 950, 0.0, 0.10, 0.28, gain=0.62, seed=1012)
    sig += noise_swell(dur, 900, 2600, 0.025, 0.115, 0.29, gain=1.0, seed=1013, power_in=1.9, power_out=1.9)
    sig += noise_swell(dur, 2600, 7200, 0.055, 0.132, 0.31, gain=0.58, seed=1014, power_in=2.0, power_out=1.8)
    sig += noise_swell(dur, 5500, 10500, 0.08, 0.145, 0.28, gain=0.22, seed=1015)
    # subtle steel shimmer trailing the edge
    start = 0.105
    shim_t = np.maximum(t - start, 0.0)
    shim_env = np.where(t > start, (1.0 - np.exp(-shim_t / 0.004)) * np.exp(-shim_t / 0.06), 0.0)
    shim = np.zeros_like(t)
    for f, a, d in ((2480, 1.0, 0.055), (3720, 0.55, 0.04), (5410, 0.35, 0.03), (6930, 0.2, 0.022)):
        shim += a * np.sin(2.0 * np.pi * f * shim_t) * np.exp(-shim_t / d)
    sig += shim * shim_env * 0.11
    sig = reverb(sig, rt60=0.45, wet=0.10, dry=1.0, size=0.9, damp_hz=7000, predelay_ms=6, seed=1101)
    finalize(sig, "sword_swing_1.wav", fade_in=0.004, fade_out=0.045)


def make_sword_swing_2() -> None:
    dur = 0.38
    t = t_array(dur)
    sig = np.zeros_like(t)
    sig += noise_swell(dur, 110, 360, 0.0, 0.075, 0.25, gain=0.36, seed=1021)
    sig += noise_swell(dur, 320, 900, 0.0, 0.095, 0.30, gain=0.58, seed=1022, power_in=1.8)
    sig += noise_swell(dur, 900, 2500, 0.02, 0.135, 0.32, gain=0.92, seed=1023, power_in=2.0, power_out=1.8)
    sig += noise_swell(dur, 2500, 6800, 0.055, 0.165, 0.34, gain=0.68, seed=1024, power_in=2.2, power_out=1.9)
    sig += noise_swell(dur, 6000, 11000, 0.09, 0.18, 0.31, gain=0.30, seed=1025, power_in=2.2)
    start = 0.145
    shim_t = np.maximum(t - start, 0.0)
    shim_env = np.where(t > start, (1.0 - np.exp(-shim_t / 0.004)) * np.exp(-shim_t / 0.075), 0.0)
    shim = np.zeros_like(t)
    for f, a, d in ((3180, 1.0, 0.075), (4760, 0.5, 0.05), (6450, 0.3, 0.035), (8240, 0.18, 0.025)):
        shim += a * np.sin(2.0 * np.pi * f * shim_t) * np.exp(-shim_t / d)
    sig += shim * shim_env * 0.10
    sig = reverb(sig, rt60=0.5, wet=0.11, dry=1.0, size=0.95, damp_hz=7500, predelay_ms=6, seed=1102)
    finalize(sig, "sword_swing_2.wav", fade_in=0.004, fade_out=0.05)


def make_sword_heavy() -> None:
    dur = 0.68
    t = t_array(dur)
    sig = np.zeros_like(t)
    sig += noise_swell(dur, 40, 115, 0.0, 0.20, 0.62, gain=0.42, seed=1031, power_in=2.0, power_out=1.4)
    sig += noise_swell(dur, 90, 290, 0.0, 0.20, 0.60, gain=0.75, seed=1032, power_in=2.1, power_out=1.6)
    sig += noise_swell(dur, 280, 900, 0.015, 0.22, 0.58, gain=1.0, seed=1033, power_in=2.2, power_out=1.7)
    sig += noise_swell(dur, 900, 2600, 0.04, 0.245, 0.52, gain=0.80, seed=1034, power_in=2.3, power_out=1.8)
    sig += noise_swell(dur, 2600, 6200, 0.07, 0.265, 0.45, gain=0.42, seed=1035, power_in=2.3, power_out=1.8)
    # second trailing low rush (heavy follow-through)
    sig += noise_swell(dur, 130, 520, 0.18, 0.38, 0.64, gain=0.26, seed=1036, power_in=2.0, power_out=1.5)
    # deep steel body ring
    ring = metal_tones(545.0, dur, [1.0, 1.58, 2.31, 3.08, 4.02], [1.0, 0.5, 0.35, 0.22, 0.12],
                       [0.10, 0.08, 0.06, 0.045, 0.03], attack=0.006, beat_hz=1.4, seed=1037)
    start = 0.20
    ring_env = swell_env(t, start, 0.27, 0.62, power_in=1.5, power_out=2.0)
    sig += ring * ring_env * 0.17
    start2 = 0.235
    shim_t = np.maximum(t - start2, 0.0)
    shim_env = np.where(t > start2, (1.0 - np.exp(-shim_t / 0.006)) * np.exp(-shim_t / 0.11), 0.0)
    shim = np.zeros_like(t)
    for f, a, d in ((1720, 1.0, 0.11), (2640, 0.55, 0.075), (3890, 0.35, 0.05), (5210, 0.2, 0.035)):
        shim += a * np.sin(2.0 * np.pi * f * shim_t) * np.exp(-shim_t / d)
    sig += shim * shim_env * 0.11
    sig = reverb(sig, rt60=0.8, wet=0.17, dry=1.0, size=1.3, damp_hz=6000, predelay_ms=10, seed=1103)
    finalize(sig, "sword_heavy.wav", fade_in=0.005, fade_out=0.07)


def make_hit_flesh() -> None:
    dur = 0.36
    t = t_array(dur)
    sig = np.zeros_like(t)
    sig += sub_thump(dur, 140.0, 46.0, decay=0.075, attack=0.002, sweep_rate=16.0, drive=1.8, gain=1.0)
    sig += noise_burst(dur, 55, 420, decay=0.055, attack=0.001, seed=2011, gain=0.80)
    # wet meaty squelch with quick amplitude roughness
    sq = noise_burst(dur, 320, 1350, decay=0.05, attack=0.0015, seed=2012, gain=1.0, order=2)
    sq *= 0.72 + 0.28 * np.sin(2.0 * np.pi * 38.0 * t + 0.6) * np.exp(-t / 0.09)
    sig += sq * 0.62
    sig += noise_burst(dur, 900, 2700, decay=0.03, attack=0.001, seed=2013, gain=0.40)
    sig += noise_burst(dur, 1900, 5600, decay=0.011, attack=0.0008, seed=2014, gain=0.36)
    # soft squelch tail
    sig += noise_swell(dur, 250, 900, 0.04, 0.09, 0.24, gain=0.22, seed=2015, power_in=1.2, power_out=1.8)
    sig = reverb(sig, rt60=0.35, wet=0.08, dry=1.0, size=0.8, damp_hz=4500, predelay_ms=4, seed=2101)
    finalize(sig, "hit_flesh.wav", fade_in=0.0015, fade_out=0.045)


def make_hit_armor() -> None:
    dur = 0.48
    t = t_array(dur)
    sig = np.zeros_like(t)
    clank = metal_tones(432.0, dur, IRON_RATIOS, IRON_AMPS,
                        [0.24, 0.19, 0.15, 0.12, 0.095, 0.075, 0.058, 0.042, 0.03],
                        attack=0.0007, beat_hz=1.9, fm_index=2.6, fm_ratio=1.74, fm_decay=0.022,
                        seed=2021, jitter=0.004, gain=1.0)
    sig += clank * 0.95
    sig += metal_tones(846.0, dur, [1.0, 1.43, 2.07, 2.74, 3.51], [1.0, 0.6, 0.4, 0.26, 0.16],
                       [0.14, 0.11, 0.085, 0.06, 0.04], attack=0.0006, beat_hz=2.6,
                       fm_index=2.2, fm_ratio=1.47, fm_decay=0.015, seed=2022, gain=0.38)
    sig += noise_burst(dur, 2400, 9000, decay=0.012, attack=0.0006, seed=2023, gain=0.55)
    sig += noise_burst(dur, 700, 3000, decay=0.03, attack=0.0008, seed=2024, gain=0.36)
    sig += sub_thump(dur, 155.0, 68.0, decay=0.045, attack=0.0015, drive=1.4, gain=0.46)
    sig = reverb(sig, rt60=0.65, wet=0.15, dry=1.0, size=1.1, damp_hz=6500, predelay_ms=6, seed=2102)
    finalize(sig, "hit_armor.wav", fade_in=0.0015, fade_out=0.05)


def make_hit_heavy() -> None:
    dur_body = 0.52
    t = t_array(dur_body)
    sig = np.zeros_like(t)
    sig += sub_thump(dur_body, 115.0, 31.0, decay=0.16, attack=0.002, sweep_rate=13.0, drive=2.2, gain=1.0)
    sig += sub_thump(dur_body, 72.0, 27.0, decay=0.23, attack=0.004, sweep_rate=8.0, drive=1.4, gain=0.55)
    sig += noise_burst(dur_body, 70, 650, decay=0.10, attack=0.001, seed=2031, gain=0.62)
    sig += noise_burst(dur_body, 480, 2600, decay=0.05, attack=0.001, seed=2032, gain=0.46)
    sig += noise_burst(dur_body, 1800, 6500, decay=0.018, attack=0.0008, seed=2033, gain=0.36)
    clang = metal_tones(188.0, dur_body, IRON_RATIOS, IRON_AMPS,
                        [0.36, 0.30, 0.24, 0.19, 0.15, 0.12, 0.09, 0.07, 0.05],
                        attack=0.0007, beat_hz=1.3, fm_index=2.8, fm_ratio=1.74, fm_decay=0.03,
                        seed=2034, jitter=0.004, gain=0.58)
    sig += clang
    sig += metal_tones(318.0, dur_body, [1.0, 1.41, 1.98, 2.63, 3.34, 4.1], [1.0, 0.62, 0.45, 0.3, 0.2, 0.12],
                       [0.26, 0.2, 0.15, 0.11, 0.08, 0.055], attack=0.0007, beat_hz=2.0,
                       fm_index=2.2, fm_ratio=1.52, fm_decay=0.02, seed=2035, jitter=0.004, gain=0.30)
    # gritty debris sweep
    debris = noise_swell(dur_body, 260, 3800, 0.02, 0.075, 0.48, gain=0.22, seed=2036, power_in=1.0, power_out=2.2)
    debris *= 0.6 + 0.4 * np.abs(np.sin(2.0 * np.pi * 31.0 * t + 0.4) * np.sin(2.0 * np.pi * 17.0 * t))
    sig += debris
    out = stereo_reverb(sig, rt60=1.0, wet=0.22, dry=1.0, size=1.45, damp_hz=5600, predelay_ms=10,
                        tail_s=0.17, seed=2103)
    finalize(out, "hit_heavy.wav", fade_in=0.002, fade_out=0.07)


def make_parry_chime() -> None:
    dur_body = 1.1
    t = t_array(dur_body)
    sig = np.zeros_like(t)
    # Iconic hollow resonant metallic bell (low hum + bright FM clang)
    bell = metal_tones(880.0, dur_body, [0.5, 1.0, 1.46, 2.0, 2.52, 3.01, 4.19, 5.43, 6.8],
                       [0.28, 1.0, 0.52, 0.42, 0.28, 0.24, 0.16, 0.10, 0.06],
                       [0.75, 0.62, 0.42, 0.34, 0.24, 0.20, 0.13, 0.09, 0.065],
                       attack=0.0008, beat_hz=1.8, fm_index=3.2, fm_ratio=1.41, fm_decay=0.055,
                       seed=2041, jitter=0.002, gain=1.0)
    sig += bell * 0.92
    sig += fm_bell(1320.0, dur_body, decay=0.36, attack=0.0015, index=2.2, mod_ratio=1.52,
                   mod_decay=0.04, beat_hz=1.1, gain=0.32)
    # brighter secondary foil ring
    sig += metal_tones(2093.0, dur_body, [1.0, 1.51, 2.12, 2.94], [1.0, 0.55, 0.32, 0.18],
                       [0.22, 0.16, 0.11, 0.07], attack=0.001, beat_hz=2.2, seed=2042, gain=0.16)
    # ping transient + dramatic low thump
    sig += noise_burst(dur_body, 2800, 11500, decay=0.009, attack=0.0005, seed=2043, gain=0.34)
    sig += noise_burst(dur_body, 900, 4000, decay=0.03, attack=0.0008, seed=2044, gain=0.20)
    sig += sub_thump(dur_body, 88.0, 32.0, decay=0.20, attack=0.004, sweep_rate=11.0, drive=1.6, gain=0.62)
    sig += noise_burst(dur_body, 45, 210, decay=0.13, attack=0.003, seed=2045, gain=0.28)
    # airy golden sparkle sweep
    sig += noise_swell(dur_body, 5000, 11000, 0.0, 0.08, 0.55, gain=0.08, seed=2046, power_in=1.2, power_out=2.0)
    out = stereo_reverb(sig, rt60=1.55, wet=0.36, dry=1.0, size=1.9, damp_hz=6500, predelay_ms=12,
                        tail_s=0.42, seed=2104)
    finalize(out, "parry_chime.wav", fade_in=0.0015, fade_out=0.11)


def make_riposte_impact() -> None:
    dur_body = 0.96
    t = t_array(dur_body)
    sig = np.zeros_like(t)
    # massive bass drop
    sig += sub_thump(dur_body, 195.0, 28.0, decay=0.27, attack=0.0015, sweep_rate=14.0, drive=2.9, gain=1.0)
    sig += sub_thump(dur_body, 62.0, 23.0, decay=0.40, attack=0.004, sweep_rate=6.0, drive=1.5, gain=0.65)
    sig += noise_burst(dur_body, 1600, 8500, decay=0.006, attack=0.0005, seed=2051, gain=0.50)
    # bone-crunch cluster
    for i, (off, g, sd) in enumerate(((0.0, 0.55, 2052), (0.026, 0.46, 2053), (0.052, 0.36, 2054), (0.082, 0.28, 2055))):
        crunch = noise_burst(0.16, 260, 1900, decay=0.032 + 0.008 * i, attack=0.001, seed=sd, gain=1.0, order=2)
        crunch *= 0.55 + 0.45 * np.abs(np.sin(2.0 * np.pi * (26.0 + 7.0 * i) * np.arange(len(crunch)) / SR))
        add_mono(sig, crunch, off, g)
    sig += noise_burst(dur_body, 55, 260, decay=0.26, attack=0.003, seed=2056, gain=0.44)
    # steel plunge: screech + heavy ringing blade
    plunge = noise_burst(dur_body, 1700, 4300, decay=0.13, attack=0.002, seed=2057, gain=1.0)
    plunge *= 0.7 + 0.3 * np.sin(2.0 * np.pi * 23.0 * t)
    sig += plunge * 0.24
    sig += metal_tones(510.0, dur_body, STEEL_RATIOS, STEEL_AMPS,
                       [0.42, 0.34, 0.27, 0.21, 0.16, 0.12, 0.09, 0.07],
                       attack=0.0008, beat_hz=1.7, fm_index=2.6, fm_ratio=1.63, fm_decay=0.035,
                       seed=2058, jitter=0.004, gain=0.32)
    sig += metal_tones(255.0, dur_body, IRON_RATIOS, IRON_AMPS,
                       [0.5, 0.42, 0.34, 0.26, 0.2, 0.15, 0.11, 0.08, 0.06],
                       attack=0.001, beat_hz=0.9, fm_index=2.0, fm_ratio=1.41, fm_decay=0.05,
                       seed=2059, jitter=0.003, gain=0.24)
    out = stereo_reverb(sig, rt60=2.0, wet=0.32, dry=1.0, size=2.1, damp_hz=5200, predelay_ms=14,
                        tail_s=0.30, seed=2105)
    finalize(out, "riposte_impact.wav", fade_in=0.0015, fade_out=0.10)


def make_block_clang() -> None:
    dur = 0.62
    t = t_array(dur)
    sig = np.zeros_like(t)
    ring = metal_tones(308.0, dur, IRON_RATIOS, IRON_AMPS,
                       [0.32, 0.26, 0.21, 0.17, 0.135, 0.11, 0.085, 0.065, 0.045],
                       attack=0.0007, beat_hz=1.5, fm_index=2.1, fm_ratio=1.63, fm_decay=0.025,
                       seed=2061, jitter=0.004, gain=1.0)
    sig += ring * 0.95
    sig += metal_tones(468.0, dur, [1.0, 1.37, 1.94, 2.48, 3.15, 3.91, 4.76], [1.0, 0.64, 0.45, 0.32, 0.2, 0.13, 0.08],
                       [0.22, 0.17, 0.13, 0.10, 0.075, 0.055, 0.04], attack=0.0006, beat_hz=2.4,
                       fm_index=2.0, fm_ratio=1.47, fm_decay=0.018, seed=2062, jitter=0.004, gain=0.44)
    sig += noise_burst(dur, 2000, 9500, decay=0.010, attack=0.0005, seed=2063, gain=0.62)
    sig += noise_burst(dur, 650, 2800, decay=0.026, attack=0.0008, seed=2064, gain=0.35)
    sig += sub_thump(dur, 140.0, 58.0, decay=0.038, attack=0.0015, drive=1.4, gain=0.42)
    sig = reverb(sig, rt60=0.7, wet=0.14, dry=1.0, size=1.15, damp_hz=6800, predelay_ms=6, seed=2106)
    finalize(sig, "block_clang.wav", fade_in=0.0012, fade_out=0.06)


# ===========================================================================
# MOVEMENT / ITEMS
# ===========================================================================
def make_roll_whoosh() -> None:
    dur = 0.55
    t = t_array(dur)
    sig = np.zeros_like(t)
    # body contact thump at roll start
    sig += sub_thump(dur, 98.0, 45.0, decay=0.065, attack=0.004, sweep_rate=12.0, drive=1.2, gain=0.38)
    # armor/leather rustle with granular friction modulation
    rustle = noise_swell(dur, 240, 2400, 0.0, 0.085, 0.36, gain=0.62, seed=3011, power_in=0.9, power_out=1.5, order=2)
    rustle *= 0.62 + 0.38 * np.abs(np.sin(2.0 * np.pi * 23.0 * t + 0.3 * np.sin(2.0 * np.pi * 4.0 * t)))
    sig += rustle
    second = noise_swell(dur, 300, 2800, 0.14, 0.3, 0.5, gain=0.22, seed=3012, power_in=1.2, power_out=1.8, order=2)
    second *= 0.6 + 0.4 * np.abs(np.sin(2.0 * np.pi * 19.0 * t + 1.1))
    sig += second
    # leather creak
    creak = metal_tones(410.0, 0.2, [1.0, 1.43, 2.05], [1.0, 0.5, 0.25], [0.06, 0.045, 0.03],
                        attack=0.02, beat_hz=5.0, seed=3013, gain=0.06)
    add_mono(sig, creak, 0.055)
    # short wind sweep
    sig += noise_swell(dur, 170, 560, 0.0, 0.17, 0.5, gain=0.54, seed=3014, power_in=1.7, power_out=1.7)
    sig += noise_swell(dur, 540, 1650, 0.04, 0.185, 0.46, gain=0.62, seed=3015, power_in=1.8, power_out=1.8)
    sig += noise_swell(dur, 1600, 4300, 0.07, 0.16, 0.38, gain=0.34, seed=3016, power_in=1.9, power_out=1.8)
    sig += noise_swell(dur, 4200, 8500, 0.1, 0.16, 0.32, gain=0.12, seed=3017)
    sig = reverb(sig, rt60=0.4, wet=0.08, dry=1.0, size=0.9, damp_hz=5500, predelay_ms=5, seed=3101)
    finalize(sig, "roll_whoosh.wav", fade_in=0.004, fade_out=0.06)


def make_footstep_stone() -> None:
    dur = 0.22
    t = t_array(dur)
    sig = np.zeros_like(t)
    sig += noise_burst(dur, 1100, 4800, decay=0.012, attack=0.0008, seed=3021, gain=0.72)
    sig += noise_burst(dur, 320, 950, decay=0.024, attack=0.001, seed=3022, gain=0.38)
    sig += sub_thump(dur, 150.0, 86.0, decay=0.03, attack=0.0015, sweep_rate=20.0, drive=1.2, gain=0.48)
    grit = noise_swell(dur, 3800, 8500, 0.012, 0.03, 0.13, gain=0.14, seed=3023, power_in=0.8, power_out=2.0)
    grit *= 0.6 + 0.4 * np.abs(np.sin(2.0 * np.pi * 67.0 * t)) * np.sin(2.0 * np.pi * 11.0 * t + 0.4) ** 2
    sig += grit
    sig = reverb(sig, rt60=0.25, wet=0.06, dry=1.0, size=0.65, damp_hz=5500, predelay_ms=3, seed=3102)
    finalize(sig, "footstep_stone.wav", fade_in=0.001, fade_out=0.035)


def make_estus_drink() -> None:
    dur_body = 1.25
    t = t_array(dur_body)
    sig = np.zeros_like(t)
    # liquid glugs / bubbles early on
    for i, (tt, f0, f1, g) in enumerate(((0.05, 260, 430, 0.24), (0.12, 310, 500, 0.20), (0.19, 240, 380, 0.17),
                                         (0.27, 340, 560, 0.14), (0.36, 280, 450, 0.11))):
        bub_t = t_array(0.09)
        freq = f0 + (f1 - f0) * np.clip(bub_t / 0.06, 0, 1)
        ph = 2.0 * np.pi * np.cumsum(freq) / SR
        bub = np.sin(ph) * (1.0 - np.exp(-bub_t / 0.004)) * np.exp(-bub_t / 0.032)
        add_mono(sig, bub, tt, g)
    liquid = noise_swell(dur_body, 180, 900, 0.0, 0.16, 0.55, gain=0.22, seed=4011, power_in=1.0, power_out=1.6, order=2)
    liquid *= 0.7 + 0.3 * np.sin(2.0 * np.pi * 9.0 * t + 0.5)
    sig += liquid
    # warm golden swell pad
    pad = np.zeros_like(t)
    for f, a, ph in ((293.66, 1.0, 0.0), (440.0, 0.62, 1.1), (587.33, 0.45, 2.0), (739.99, 0.34, 0.6),
                     (880.0, 0.20, 1.7), (659.25, 0.22, 2.6)):
        vib = 0.0025 * np.sin(2.0 * np.pi * (4.3 + 0.2 * a) * t + ph)
        phase = 2.0 * np.pi * f * t + np.cumsum(vib * 2.0 * np.pi * f) / SR + ph
        pad += a * (np.sin(phase) + 0.22 * np.sin(2.0 * phase + 0.4))
    sig += pad * swell_env(t, 0.04, 0.42, 1.24, power_in=1.3, power_out=1.5) * 0.24
    # crystalline golden chime arpeggio
    for tt, f, g, dec in ((0.28, 587.33, 0.30, 0.62), (0.40, 880.0, 0.30, 0.55), (0.52, 1174.66, 0.27, 0.50),
                          (0.64, 1479.98, 0.22, 0.45), (0.78, 1318.51, 0.16, 0.42), (0.9, 1760.0, 0.13, 0.32)):
        add_mono(sig, fm_bell(f, 0.75, decay=dec, attack=0.004, index=1.8, mod_ratio=2.0, mod_decay=0.08,
                              beat_hz=1.2, gain=g), tt)
    # airy golden shimmer
    sig += noise_swell(dur_body, 4200, 11500, 0.2, 0.72, 1.24, gain=0.055, seed=4012, power_in=1.5, power_out=1.6)
    for f, a, ph in ((2349.3, 1.0, 0.0), (2960.0, 0.6, 1.2), (3520.0, 0.45, 2.1)):
        shim = np.sin(2.0 * np.pi * f * t + ph + 0.3 * np.sin(2.0 * np.pi * 5.0 * t + ph))
        sig += shim * swell_env(t, 0.35, 0.78, 1.24, 1.5, 1.8) * 0.035 * a
    out = stereo_reverb(sig, rt60=1.8, wet=0.34, dry=1.0, size=1.9, damp_hz=7500, predelay_ms=12,
                        tail_s=0.35, seed=4101)
    finalize(out, "estus_drink.wav", fade_in=0.006, fade_out=0.14)


def make_soul_absorb() -> None:
    dur_body = 1.15
    t = t_array(dur_body)
    sig = np.zeros_like(t)
    # ethereal rising harmonic voices
    for f0, f1, a, curve, ph in ((196.0, 392.0, 0.55, 1.3, 0.0), (293.66, 587.33, 0.46, 1.35, 1.1),
                                 (392.0, 783.99, 0.34, 1.4, 2.2), (587.33, 1174.66, 0.20, 1.5, 0.7),
                                 (98.0, 146.83, 0.32, 1.0, 1.9)):
        u = np.clip(t / 0.95, 0.0, 1.0) ** curve
        f = f0 * (f1 / f0) ** u
        vib = 0.006 * np.sin(2.0 * np.pi * (5.2 + 0.3 * a) * t + ph) * np.clip(t / 0.3, 0, 1)
        phase = 2.0 * np.pi * np.cumsum(f * (1.0 + vib)) / SR + ph
        voice = np.sin(phase) + 0.30 * np.sin(2.0 * phase + 0.4) + 0.12 * np.sin(3.0 * phase + 0.9)
        sig += voice * swell_env(t, 0.02, 0.68, 1.14, power_in=1.2, power_out=1.8) * a * 0.28
    # breathy rising whisper
    sig += noise_swell(dur_body, 520, 1700, 0.0, 0.52, 1.12, gain=0.42, seed=4021, power_in=1.5, power_out=1.8, order=2)
    sig += noise_swell(dur_body, 1500, 4800, 0.15, 0.72, 1.13, gain=0.26, seed=4022, power_in=1.7, power_out=1.8)
    sig += noise_swell(dur_body, 4000, 9500, 0.35, 0.86, 1.14, gain=0.12, seed=4023, power_in=1.8, power_out=1.8)
    # delicate chime sparkles
    for tt, f, g in ((0.48, 880.0, 0.22), (0.64, 1318.51, 0.20), (0.78, 1760.0, 0.17),
                     (0.88, 2217.46, 0.12), (0.96, 2637.02, 0.09)):
        add_mono(sig, fm_bell(f, 0.55, decay=0.42, attack=0.005, index=1.6, mod_ratio=2.0,
                              mod_decay=0.07, beat_hz=1.6, gain=g), tt)
    out = stereo_reverb(sig, rt60=2.0, wet=0.40, dry=1.0, size=2.0, damp_hz=7200, predelay_ms=14,
                        tail_s=0.45, seed=4102)
    finalize(out, "soul_absorb.wav", fade_in=0.008, fade_out=0.18)


# ===========================================================================
# WORLD / UI
# ===========================================================================
def _crackle(dur: float, seed: int, low: float = 1300.0, high: float = 7000.0, decay_range=(0.005, 0.022)) -> np.ndarray:
    rng = np.random.default_rng(seed)
    decay = rng.uniform(*decay_range)
    n = n_samples(min(dur, max(0.03, decay * 6.0)))
    t = np.arange(n) / SR
    noise = filtered_noise(n, low, high, seed + 7, order=2)
    attack = rng.uniform(0.0004, 0.0015)
    env = (1.0 - np.exp(-t / attack)) * np.exp(-t / decay)
    return noise * env


def make_bonfire_lit() -> None:
    dur_body = 1.5
    t = t_array(dur_body)
    sig = np.zeros_like(t)
    # ignition "fwoomp" + hollow flame whoosh (peak early so the fire catches at once)
    sig += sub_thump(dur_body, 76.0, 32.0, decay=0.30, attack=0.004, sweep_rate=10.0, drive=1.8, gain=0.95)
    sig += noise_burst(dur_body, 55, 320, decay=0.10, attack=0.004, seed=5010, gain=0.55, order=2)
    sig += noise_swell(dur_body, 65, 280, 0.0, 0.15, 0.95, gain=0.92, seed=5011, power_in=1.5, power_out=1.25)
    sig += noise_swell(dur_body, 260, 900, 0.0, 0.17, 1.0, gain=1.08, seed=5012, power_in=1.6, power_out=1.4)
    sig += noise_swell(dur_body, 900, 2600, 0.02, 0.20, 1.05, gain=0.66, seed=5013, power_in=1.7, power_out=1.5)
    sig += noise_swell(dur_body, 2600, 6500, 0.04, 0.23, 1.1, gain=0.36, seed=5014, power_in=1.8, power_out=1.6)
    sig += noise_swell(dur_body, 6000, 11000, 0.08, 0.26, 0.9, gain=0.09, seed=5015, power_in=1.8, power_out=1.8)
    # low resonant warm chord (D minor)
    chord = np.zeros_like(t)
    for f, a, ph in ((73.42, 0.75, 0.0), (110.0, 0.40, 1.2), (146.83, 0.42, 2.0), (174.61, 0.28, 0.6), (220.0, 0.16, 1.7)):
        vib = 0.003 * np.sin(2.0 * np.pi * 4.1 * t + ph)
        phase = 2.0 * np.pi * f * t + np.cumsum(vib * 2.0 * np.pi * f) / SR + ph
        chord += a * (np.sin(phase) + 0.25 * np.sin(2.0 * phase + 0.5) + 0.08 * np.sin(3.0 * phase + 1.0))
    sig += chord * env_rise_hold_decay(t, rise=0.20, hold_until=0.50, tau=1.0, delay=0.05) * 0.34
    # sizzle tail
    sizzle = noise_swell(dur_body, 3000, 9000, 0.15, 0.5, 1.45, gain=0.11, seed=5017, power_in=1.4, power_out=1.7)
    sizzle *= 0.75 + 0.25 * np.sin(2.0 * np.pi * 14.0 * t)
    sig += sizzle
    stereo_buf = np.stack([sig, sig])
    # crackles and embers, panned across the stereo field
    rng = np.random.default_rng(5016)
    times = np.sort(rng.uniform(0.10, 1.32, 36))
    for i, tt in enumerate(times):
        g = rng.uniform(0.06, 0.20) * (1.0 - 0.45 * tt / 1.4)
        pan = rng.uniform(-0.7, 0.7)
        snap = _crackle(0.16, 5100 + i * 3, rng.uniform(1100, 2400), rng.uniform(5000, 9000))
        add_pan(stereo_buf, snap, tt, pan, g)
    out = stereo_reverb_stereo(stereo_buf, rt60=1.6, wet=0.28, dry=1.0, size=1.8, damp_hz=5600,
                                      predelay_ms=14, tail_s=0.30, seed=5101)
    finalize(out, "bonfire_lit.wav", fade_in=0.003, fade_out=0.16)


def make_bonfire_loop() -> None:
    loop_s, xfade_s = 4.0, 0.7
    gen_dur = loop_s + xfade_s
    n = n_samples(gen_dur)
    t = np.arange(n) / SR
    gen = np.zeros((2, n))
    # continuous warm fire bed + low rumble per channel
    for ch in range(2):
        bed = pink_noise(n, 5201 + ch * 17)
        bed = fft_filter(bed, 65, 480, order=2)
        bed /= np.std(bed) + 1e-12
        lfo1 = 0.72 + 0.28 * np.sin(2.0 * np.pi * 0.23 * t + ch * 1.3) * np.sin(2.0 * np.pi * 0.11 * t + 0.4 + ch)
        flame = filtered_noise(n, 420, 1900, 5211 + ch * 13, order=2)
        lfo2 = 0.65 + 0.35 * np.sin(2.0 * np.pi * 0.37 * t + 1.7 + ch * 0.9) * np.sin(2.0 * np.pi * 0.17 * t + ch * 0.5)
        hiss = filtered_noise(n, 1900, 5800, 5221 + ch * 11, order=2)
        rumble = filtered_noise(n, 32, 110, 5231 + ch * 7, order=2)
        lfo3 = 0.7 + 0.3 * np.sin(2.0 * np.pi * 0.13 * t + ch * 2.0)
        gen[ch] += bed * lfo1 * 0.46 + flame * lfo2 * 0.20 + hiss * (0.75 + 0.25 * lfo2) * 0.06 + rumble * lfo3 * 0.26
    # crackles (short dry snaps, double-pops, occasional low pop)
    rng = np.random.default_rng(5240)
    count = 48
    times = np.sort(rng.uniform(0.02, gen_dur - 0.15, count))
    for i, tt in enumerate(times):
        pan = rng.uniform(-0.85, 0.85)
        if i % 7 == 0:
            # bigger woody pop + low thump
            snap = _crackle(0.18, 5300 + i * 5, 700, 4200, (0.012, 0.035))
            add_pan(gen, snap, tt, pan, rng.uniform(0.30, 0.50))
            add_pan(gen, sub_thump(0.22, 150.0, 62.0, decay=0.05, attack=0.002, gain=1.0), tt, pan, rng.uniform(0.10, 0.17))
        else:
            snap = _crackle(0.14, 5400 + i * 5, rng.uniform(1200, 2600), rng.uniform(5200, 9200), (0.004, 0.022))
            g = rng.uniform(0.10, 0.34)
            add_pan(gen, snap, tt, pan, g)
            if rng.random() < 0.35:
                add_pan(gen, _crackle(0.1, 5500 + i * 5, 1500, 7500, (0.004, 0.015)), tt + rng.uniform(0.018, 0.04), pan, g * 0.6)
    out = loop_crossfade(gen, loop_s, xfade_s, equal_power=True)
    finalize(out, "bonfire_loop.wav", peak=0.80, loop=True)


def make_lever_clank() -> None:
    dur_body = 0.62
    sig = np.zeros(n_samples(dur_body))
    # initial hard clack
    add_mono(sig, metal_tones(262.0, 0.5, IRON_RATIOS, IRON_AMPS,
                              [0.22, 0.18, 0.14, 0.11, 0.088, 0.068, 0.05, 0.038, 0.028],
                              attack=0.0007, beat_hz=1.5, fm_index=2.3, fm_ratio=1.68, fm_decay=0.022,
                              seed=6011, jitter=0.004, gain=0.72), 0.0)
    add_mono(sig, noise_burst(0.16, 1200, 6200, decay=0.013, attack=0.0006, seed=6012, gain=0.48), 0.0)
    add_mono(sig, sub_thump(0.26, 128.0, 55.0, decay=0.055, attack=0.0015, drive=1.5, gain=0.55), 0.0)
    # ratchet clicks
    for tt, f, g in ((0.10, 430.0, 0.34), (0.19, 470.0, 0.30), (0.27, 445.0, 0.27), (0.34, 505.0, 0.24)):
        click = metal_tones(f, 0.16, [1.0, 1.47, 2.06, 2.74, 3.4], [1.0, 0.6, 0.38, 0.24, 0.14],
                            [0.06, 0.05, 0.038, 0.028, 0.02], attack=0.0005, beat_hz=2.0,
                            fm_index=1.8, fm_ratio=1.55, fm_decay=0.012, seed=6020 + int(tt * 100), gain=g)
        add_mono(sig, click, tt)
        add_mono(sig, noise_burst(0.06, 1800, 7000, decay=0.006, attack=0.0005, seed=6030 + int(tt * 100), gain=g * 0.7), tt)
    # heavy final lock clank
    lock = metal_tones(205.0, 0.5, IRON_RATIOS, IRON_AMPS,
                       [0.32, 0.26, 0.21, 0.16, 0.125, 0.095, 0.07, 0.052, 0.038],
                       attack=0.0007, beat_hz=1.1, fm_index=2.6, fm_ratio=1.74, fm_decay=0.03,
                       seed=6041, jitter=0.004, gain=0.78)
    add_mono(sig, lock, 0.42)
    add_mono(sig, sub_thump(0.3, 92.0, 40.0, decay=0.09, attack=0.002, drive=1.5, gain=0.62), 0.42)
    add_mono(sig, noise_burst(0.16, 300, 2400, decay=0.035, attack=0.0008, seed=6042, gain=0.34), 0.42)
    add_mono(sig, noise_burst(0.1, 2200, 7500, decay=0.01, attack=0.0005, seed=6043, gain=0.30), 0.42)
    out = stereo_reverb(sig, rt60=1.0, wet=0.22, dry=1.0, size=1.4, damp_hz=5600, predelay_ms=10,
                        tail_s=0.28, seed=6101)
    finalize(out, "lever_clank.wav", fade_in=0.0015, fade_out=0.075)


def make_gate_open() -> None:
    dur_body = 2.15
    n = n_samples(dur_body)
    t = np.arange(n) / SR
    sig = np.zeros((2, n))
    rng = np.random.default_rng(6110)
    # initial lock release clank at t=0
    clank = metal_tones(238.0, 0.6, IRON_RATIOS, IRON_AMPS,
                        [0.30, 0.24, 0.19, 0.15, 0.115, 0.088, 0.065, 0.048, 0.035],
                        attack=0.0007, beat_hz=1.3, fm_index=2.4, fm_ratio=1.7, fm_decay=0.025,
                        seed=6111, jitter=0.004, gain=0.72)
    add_centered(sig, clank, 0.0)
    add_centered(sig, sub_thump(0.3, 118.0, 46.0, decay=0.075, attack=0.0015, drive=1.5, gain=0.55), 0.0)
    add_centered(sig, noise_burst(0.12, 1400, 7000, decay=0.012, attack=0.0005, seed=6112, gain=0.42), 0.0)
    # grinding chains + stone/iron rumble (0.12 -> 2.02s)
    grind_env = swell_env(t, 0.10, 0.62, 2.05, power_in=1.0, power_out=1.2)
    for ch in range(2):
        chain = filtered_noise(n, 650, 3300, 6121 + ch * 9, order=2)
        rattle = 0.50 + 0.50 * np.abs(np.sin(2.0 * np.pi * 21.0 * t + 0.7 * np.sin(2.0 * np.pi * 3.1 * t + ch)))
        sig[ch] += chain * rattle * grind_env * 0.40
        low = filtered_noise(n, 48, 330, 6131 + ch * 7, order=2)
        lfo_low = 0.68 + 0.32 * np.sin(2.0 * np.pi * 6.6 * t + 1.3 * np.sin(2.0 * np.pi * 1.7 * t + ch * 0.8) + ch)
        sig[ch] += low * lfo_low * grind_env * 0.56
    # creaking metallic groan (slow pitch bend)
    groan_t = t_array(2.0)
    g_env = swell_env(groan_t, 0.0, 0.55, 1.95, 1.2, 1.5)
    f_groan = 138.0 + 34.0 * np.clip(groan_t / 0.7, 0, 1) - 22.0 * np.clip((groan_t - 0.7) / 1.2, 0, 1)
    ph = 2.0 * np.pi * np.cumsum(f_groan) / SR
    groan = (np.sin(ph) + 0.5 * np.sin(2.0 * ph) + 0.3 * np.sin(3.0 * ph + 0.4)) * (0.7 + 0.3 * np.sin(2.0 * np.pi * 9.0 * groan_t))
    groan = fft_filter(groan, 90, 620, order=2)
    add_centered(sig, groan * g_env * 0.23, 0.14)
    # chain-link clinks throughout
    count = 40
    for i in range(count):
        tt = 0.16 + (2.0 - 0.16) * (i + rng.uniform(-0.3, 0.3)) / count
        f = rng.uniform(760, 1450)
        g = rng.uniform(0.08, 0.19) * (0.7 + 0.3 * np.sin(np.pi * np.clip((tt - 0.1) / 2.0, 0, 1)))
        link = metal_tones(f, 0.14, [1.0, 1.44, 2.07, 2.83], [1.0, 0.55, 0.35, 0.2],
                           [0.035, 0.028, 0.02, 0.014], attack=0.0005, beat_hz=3.0, seed=6200 + i, gain=g)
        add_pan(sig, link, tt, rng.uniform(-0.8, 0.8))
        if i % 3 == 0:
            add_pan(sig, _crackle(0.08, 6300 + i, 900, 5200, (0.004, 0.012)), tt + 0.02, rng.uniform(-0.7, 0.7), g * 0.8)
    # final heavy clunk as gate settles
    lock = metal_tones(148.0, 0.65, IRON_RATIOS, IRON_AMPS,
                       [0.42, 0.34, 0.27, 0.21, 0.16, 0.12, 0.09, 0.065, 0.048],
                       attack=0.0007, beat_hz=0.9, fm_index=2.6, fm_ratio=1.7, fm_decay=0.035,
                       seed=6141, jitter=0.004, gain=0.88)
    add_centered(sig, lock, 2.02)
    add_centered(sig, sub_thump(0.4, 86.0, 34.0, decay=0.11, attack=0.002, drive=1.7, gain=0.72), 2.02)
    add_centered(sig, noise_burst(0.2, 180, 2000, decay=0.04, attack=0.0008, seed=6142, gain=0.42), 2.02)
    add_centered(sig, noise_burst(0.12, 2000, 7500, decay=0.012, attack=0.0005, seed=6143, gain=0.32), 2.02)
    out0 = np.stack([reverb(sig[0], rt60=1.6, wet=0.28, dry=1.0, size=1.85, damp_hz=5600, predelay_ms=12, tail_s=0.35, seed=6101),
                     reverb(sig[1], rt60=1.6, wet=0.28, dry=1.0, size=1.9, damp_hz=5400, predelay_ms=15, tail_s=0.35, seed=6312)])
    finalize(out0, "gate_open.wav", fade_in=0.002, fade_out=0.12)


def make_fog_enter() -> None:
    dur_body = 1.35
    t = t_array(dur_body)
    sig = np.zeros((2, n_samples(dur_body)))
    env_wind = swell_env(t, 0.0, 0.52, 1.34, power_in=0.9, power_out=1.4)
    # pale violet mist chord is layered directly into each stereo channel below
    for ch in range(2):
        w1 = filtered_noise(len(t), 280, 1100, 6201 + ch * 13, order=2)
        w2 = filtered_noise(len(t), 1000, 3000, 6211 + ch * 11, order=2)
        w3 = filtered_noise(len(t), 3000, 7500, 6221 + ch * 7, order=2)
        w4 = filtered_noise(len(t), 7000, 12000, 6231 + ch * 5, order=2)
        sig[ch] += (w1 * 0.52 + w2 * 0.42 * swell_env(t, 0.1, 0.58, 1.3, 1.4, 1.6)
                    + w3 * 0.20 * swell_env(t, 0.22, 0.66, 1.3, 1.5, 1.7)
                    + w4 * 0.07 * swell_env(t, 0.35, 0.78, 1.25, 1.5, 1.8)) * env_wind
    # pale choir-like chord with slow swell and shimmer
    for f, a, ph in ((293.66, 0.52, 0.0), (349.23, 0.40, 1.0), (440.0, 0.46, 2.0), (523.25, 0.32, 0.5),
                     (659.25, 0.22, 1.6), (880.0, 0.10, 2.4)):
        for ch, det in enumerate((-1.0, 1.0)):
            vib = 0.004 * np.sin(2.0 * np.pi * (4.6 + 0.15 * a) * t + ph + det * 0.6)
            phase = 2.0 * np.pi * (f + det * 0.35) * t + np.cumsum(vib * 2.0 * np.pi * f) / SR + ph + det * 0.3
            sig[ch] += (np.sin(phase) + 0.22 * np.sin(2.0 * phase + 0.2)) * a * swell_env(t, 0.05, 0.66, 1.34, 1.3, 1.5) * 0.19
    # shimmering grains
    rng = np.random.default_rng(6240)
    for i in range(16):
        tt = rng.uniform(0.25, 1.1)
        f = rng.uniform(1600, 4200)
        grain_t = t_array(0.35)
        grain = np.sin(2.0 * np.pi * f * grain_t + 0.6 * np.sin(2.0 * np.pi * 9.0 * grain_t)) * swell_env(grain_t, 0.0, 0.08, 0.34, 1.2, 2.0)
        add_pan(sig, grain, tt, rng.uniform(-0.8, 0.8), rng.uniform(0.015, 0.04))
    L = reverb(sig[0], rt60=2.2, wet=0.38, dry=1.0, size=2.2, damp_hz=6200, predelay_ms=16, tail_s=0.35, seed=6201)
    R = reverb(sig[1], rt60=2.2, wet=0.38, dry=1.0, size=2.28, damp_hz=5850, predelay_ms=19, tail_s=0.35, seed=6412)
    finalize(np.stack([L, R]), "fog_enter.wav", fade_in=0.006, fade_out=0.18)


def make_player_hurt() -> None:
    dur = 0.5
    t = t_array(dur)
    sig = np.zeros_like(t)
    # sharp impact thud
    sig += sub_thump(dur, 122.0, 48.0, decay=0.07, attack=0.0015, sweep_rate=15.0, drive=1.5, gain=0.90)
    sig += noise_burst(dur, 140, 900, decay=0.035, attack=0.001, seed=7011, gain=0.46)
    sig += noise_burst(dur, 1500, 6000, decay=0.008, attack=0.0006, seed=7012, gain=0.28)
    # short pained grunt (voiced saw through formants, falling pitch)
    gdur = 0.26
    gt = t_array(gdur)
    f0 = 168.0 * (122.0 / 168.0) ** np.clip(gt / 0.24, 0, 1)
    f0 *= 1.0 + 0.012 * np.sin(2.0 * np.pi * 28.0 * gt)
    ph = 2.0 * np.pi * np.cumsum(f0) / SR
    src = np.zeros_like(gt)
    for k in range(1, 16):
        src += (1.0 / k ** 0.9) * np.sin(k * ph + 0.2 * k)
    grunt = (0.55 * fft_filter(src, 380, 850, 2) + 0.42 * fft_filter(src, 950, 1650, 2)
             + 0.22 * fft_filter(src, 2250, 3100, 2))
    genv = swell_env(gt, 0.0, 0.03, 0.24, power_in=1.0, power_out=1.3)
    breath = noise_burst(0.26, 700, 3200, decay=0.065, attack=0.004, seed=7013, gain=0.22)
    add_mono(sig, grunt * genv * 0.55 + breath, 0.012)
    # low ringing aftermath
    ring = np.zeros_like(t)
    for f, a, d in ((188.0, 1.0, 0.24), (283.0, 0.55, 0.18), (414.0, 0.3, 0.12)):
        ring += a * np.sin(2.0 * np.pi * f * t + 0.4) * (1.0 - np.exp(-t / 0.02)) * np.exp(-t / d)
    sig += ring * 0.13
    sig = reverb(sig, rt60=0.65, wet=0.14, dry=1.0, size=1.15, damp_hz=5200, predelay_ms=8, seed=7101)
    finalize(sig, "player_hurt.wav", fade_in=0.0015, fade_out=0.055)


def make_you_died() -> None:
    dur = 2.8
    n = n_samples(dur)
    t = np.arange(n) / SR
    body = np.zeros((2, n))
    # Low D-minor brass / cello drone with detuned stereo unison
    chord = [(36.71, 0.30), (73.42, 0.58), (110.0, 0.34), (146.83, 0.27), (174.61, 0.21),
             (220.0, 0.11), (293.66, 0.06)]
    env_main = env_rise_hold_decay(t, rise=0.55, hold_until=0.85, tau=1.35, delay=0.10)
    env_bright = env_rise_hold_decay(t, rise=0.32, hold_until=0.45, tau=0.55, delay=0.08)
    for ch, sign in enumerate((-1.0, 1.0)):
        raw = np.zeros(n)
        for f, amp in chord:
            wide = 0.0 if f < 160 else 1.0  # keep bass mono-solid, widen upper brass
            det = 1.0 + sign * wide * 0.00045
            vib = 0.0022 * np.sin(2.0 * np.pi * 4.1 * t + 0.35 * f + ch * wide) * np.clip(t / 0.8, 0, 1)
            base_ph = 2.0 * np.pi * f * det * t + np.cumsum(vib * 2.0 * np.pi * f) / SR + 0.32 * ch * wide
            for h in range(1, 9):
                raw += amp * (1.0 / h ** 1.05) * np.sin(h * base_ph + 0.2 * h)
        dark = fft_filter(raw, 24, 360, order=2)
        bright = fft_filter(raw, 40, 1500, order=2)
        body[ch] += (dark * 0.78 + bright * (0.42 + 0.58 * env_bright)) * env_main
        # deep sub pedal (identical in both channels for mono-compatible weight)
        sub_ph = 2.0 * np.pi * 36.71 * t
        body[ch] += 0.22 * np.sin(sub_ph) * env_rise_hold_decay(t, 0.45, 0.9, 1.4, 0.05)
    # Hollow doom bell toll at the start
    bell = metal_tones(73.42, dur, [0.5, 1.0, 1.19, 1.5, 2.0, 2.52, 3.02, 4.0],
                       [0.45, 1.0, 0.50, 0.30, 0.42, 0.22, 0.16, 0.08],
                       [1.7, 1.5, 1.05, 0.8, 0.72, 0.45, 0.34, 0.22],
                       attack=0.002, beat_hz=0.55, fm_index=2.2, fm_ratio=1.41, fm_decay=0.12,
                       seed=7111, jitter=0.002, gain=0.62)
    add_centered(body, bell, 0.02)
    add_centered(body, noise_burst(0.3, 180, 1800, decay=0.04, attack=0.001, seed=7112, gain=0.16), 0.02)
    add_centered(body, sub_thump(0.7, 62.0, 29.0, decay=0.35, attack=0.006, drive=1.8, gain=0.55, sweep_rate=9.0), 0.02)
    # subtle high ominous cello suspension
    susp = np.zeros(n)
    for f, a in ((466.16, 0.5), (440.0, 0.4)):
        susp += a * np.sin(2.0 * np.pi * f * t + 0.5 * np.sin(2.0 * np.pi * 4.4 * t)) * env_rise_hold_decay(t, 1.0, 1.2, 0.6, 0.2)
    add_centered(body, susp * 0.045, 0.0)
    out = stereo_reverb_stereo(body, rt60=2.6, wet=0.32, dry=1.0, size=2.35, damp_hz=4200, predelay_ms=18, seed=7101)
    finalize(out, "you_died.wav", fade_in=0.012, fade_out=0.55)


def make_boss_slain() -> None:
    dur = 3.2
    n = n_samples(dur)
    t = np.arange(n) / SR
    body = np.zeros((2, n))
    # Majestic dark-cathedral brass chord (D minor spread across registers)
    chord = [(73.42, 0.45), (110.0, 0.40), (146.83, 0.46), (174.61, 0.34), (220.0, 0.40),
             (293.66, 0.34), (349.23, 0.26), (440.0, 0.22), (587.33, 0.10)]
    env_main = env_rise_hold_decay(t, rise=0.42, hold_until=1.45, tau=0.78, delay=0.03)
    env_bright = env_rise_hold_decay(t, rise=0.30, hold_until=0.8, tau=0.85, delay=0.05)
    for ch, sign in enumerate((-1.0, 1.0)):
        raw = np.zeros(n)
        for f, amp in chord:
            wide = 0.0 if f < 160 else 1.0  # keep low brass center-solid, widen upper voices
            det = 1.0 + sign * wide * 0.00042
            vib = 0.0024 * np.sin(2.0 * np.pi * 4.6 * t + 0.2 * f + ch * wide) * np.clip(t / 0.5, 0, 1)
            base_ph = 2.0 * np.pi * f * det * t + np.cumsum(vib * 2.0 * np.pi * f) / SR + 0.28 * ch * wide
            for h in range(1, 11):
                raw += amp * (1.0 / h ** 1.0) * np.sin(h * base_ph + 0.15 * h)
        dark = fft_filter(raw, 45, 520, order=2)
        bright = fft_filter(raw, 80, 2400, order=2)
        body[ch] += (dark * 0.80 + bright * (0.30 * env_main + 0.42 * env_bright)) * env_main
    # Low timpani / drum hit underneath
    add_centered(body, sub_thump(0.9, 96.0, 40.0, decay=0.36, attack=0.004, sweep_rate=10.0, drive=1.5, gain=0.48), 0.03)
    add_centered(body, noise_burst(0.5, 55, 260, decay=0.12, attack=0.003, seed=8011, gain=0.26), 0.03)
    # Resonant cathedral bells (D minor arpeggio)
    for tt, f, g, dec in ((0.05, 587.33, 0.30, 1.35), (0.22, 880.0, 0.28, 1.3), (0.40, 1174.66, 0.26, 1.25),
                          (0.58, 1396.91, 0.22, 1.05), (0.80, 1760.0, 0.16, 0.9), (1.02, 2349.32, 0.10, 0.7)):
        add_centered(body, fm_bell(f, dur - tt, decay=dec, attack=0.003, index=2.2, mod_ratio=1.41,
                                   mod_decay=0.09, beat_hz=0.9, gain=g), tt)
    # Shimmering high choir/air layer
    for ch in range(2):
        for f, a, ph in ((1174.66, 0.5, 0.0), (1760.0, 0.36, 1.2), (2349.32, 0.22, 2.3), (1396.91, 0.3, 0.7)):
            fdet = f * (1.0 + (ch - 0.5) * 0.0005)
            sig = np.sin(2.0 * np.pi * fdet * t + ph + 0.35 * np.sin(2.0 * np.pi * 4.5 * t + ph))
            body[ch] += sig * swell_env(t, 0.35, 1.25, 3.1, 1.3, 1.4) * a * 0.035
        air = filtered_noise(n, 3200, 8500, 8021 + ch * 7, order=2)
        body[ch] += air * swell_env(t, 0.4, 1.3, 3.1, 1.4, 1.5) * 0.045
    out = stereo_reverb_stereo(body, rt60=3.0, wet=0.36, dry=1.0, size=2.55, damp_hz=6500, predelay_ms=20, seed=8101)
    finalize(out, "boss_slain.wav", fade_in=0.008, fade_out=0.55)


# ===========================================================================
# ENEMIES / BOSSES
# ===========================================================================
def make_bell_toll() -> None:
    dur_body = 1.78
    prime = 146.83  # D3 bronze cathedral bell
    t = t_array(dur_body)
    sig = np.zeros_like(t)
    bell = metal_tones(prime, dur_body, BRONZE_RATIOS, BRONZE_AMPS, BRONZE_DECAYS,
                       attack=0.0015, beat_hz=0.65, fm_index=2.4, fm_ratio=1.41, fm_decay=0.07,
                       seed=9011, jitter=0.0025, gain=1.0)
    sig += bell
    # strike brightness / clapper
    sig += fm_bell(prime * 2.0, dur_body, decay=0.75, attack=0.001, index=3.0, mod_ratio=1.52,
                   mod_decay=0.06, beat_hz=1.1, gain=0.34)
    sig += fm_bell(prime * 3.01, dur_body, decay=0.45, attack=0.001, index=2.0, mod_ratio=1.41,
                   mod_decay=0.04, beat_hz=1.4, gain=0.16)
    sig += noise_burst(dur_body, 700, 5200, decay=0.016, attack=0.0008, seed=9012, gain=0.34)
    sig += noise_burst(dur_body, 180, 1500, decay=0.05, attack=0.001, seed=9013, gain=0.24)
    sig += sub_thump(dur_body, 92.0, 48.0, decay=0.10, attack=0.003, sweep_rate=12.0, drive=1.4, gain=0.34)
    # air shimmer / bronze wash
    sig += noise_swell(dur_body, 2500, 9000, 0.0, 0.12, 1.2, gain=0.06, seed=9014, power_in=1.2, power_out=1.8)
    out = stereo_reverb(sig, rt60=2.8, wet=0.36, dry=1.0, size=2.55, damp_hz=5600, predelay_ms=18,
                        tail_s=0.42, seed=9101)
    finalize(out, "bell_toll.wav", fade_in=0.002, fade_out=0.28)


def make_boss_roar() -> None:
    dur_body = 1.35
    n = n_samples(dur_body)
    t = np.arange(n) / SR
    sig = np.zeros((2, n))
    # pitch contour: growl rises then falls
    f_core = 56.0 + 34.0 * np.clip(t / 0.32, 0, 1) * (1.0 - np.clip((t - 0.32) / 1.0, 0, 1) * 0.62)
    f_core *= 1.0 + 0.035 * np.sin(2.0 * np.pi * 27.0 * t) + 0.02 * np.sin(2.0 * np.pi * 43.0 * t + 0.8)
    env_main = swell_env(t, 0.0, 0.14, 1.34, power_in=0.9, power_out=1.8)
    env_main *= 0.80 + 0.20 * np.sin(2.0 * np.pi * 27.0 * t + 0.3) * np.sin(2.0 * np.pi * 41.0 * t + 1.1)
    # distorted low-frequency core (saw-ish additive + sub-fifths)
    ph_core = 2.0 * np.pi * np.cumsum(f_core) / SR
    core = np.zeros(n)
    for h in range(1, 22):
        core += (1.0 / h ** 0.85) * np.sin(h * ph_core + 0.13 * h)
    core = saturate(core * 0.55, drive=3.2)
    # second voice (tritone-ish roar layer)
    f_hi = f_core * 1.48 * (1.0 + 0.015 * np.sin(2.0 * np.pi * 33.0 * t + 0.4))
    ph_hi = 2.0 * np.pi * np.cumsum(f_hi) / SR
    core2 = np.zeros(n)
    for h in range(1, 14):
        core2 += (1.0 / h ** 0.95) * np.sin(h * ph_hi + 0.2 * h)
    core2 = saturate(core2 * 0.5, drive=2.4)
    for ch in range(2):
        # formant-weighted parallel bands
        src = core + 0.42 * core2
        growl = (1.0 * fft_filter(src, 95, 380, 2) + 0.72 * fft_filter(src, 360, 820, 2)
                 + 0.55 * fft_filter(src, 760, 1500, 2) + 0.38 * fft_filter(src, 1400, 2900, 2)
                 + 0.22 * fft_filter(src, 2800, 5600, 2))
        noise = filtered_noise(n, 160, 3600, 9111 + ch * 13, order=2)
        noise = saturate(noise * 0.9 * env_main * (0.7 + 0.3 * np.sin(2.0 * np.pi * 27.0 * t + 0.9 * ch)), 1.8)
        nform = (0.8 * fft_filter(noise, 140, 520, 2) + 0.7 * fft_filter(noise, 480, 1300, 2)
                 + 0.45 * fft_filter(noise, 1250, 3000, 2) + 0.25 * fft_filter(noise, 2800, 5600, 2))
        sig[ch] += (growl * 0.72 + nform * 0.62) * env_main
        # sub rumble
        sub = np.sin(2.0 * np.pi * 38.0 * t + ch * 0.5) * (0.7 + 0.3 * np.sin(2.0 * np.pi * 13.0 * t + ch))
        sig[ch] += sub * env_main * 0.36
        rumble = filtered_noise(n, 28, 95, 9121 + ch * 17, order=2)
        sig[ch] += rumble * env_main * 0.30
    # cinder eruption / ember spit
    add_centered(sig, noise_swell(dur_body, 1200, 6200, 0.03, 0.25, 1.0, gain=0.34, seed=9131, power_in=1.0, power_out=1.9), 0.0)
    rng = np.random.default_rng(9140)
    for i in range(18):
        tt = rng.uniform(0.08, 0.85)
        g = rng.uniform(0.10, 0.25) * (1.0 - 0.5 * tt)
        add_pan(sig, _crackle(0.12, 9200 + i * 3, rng.uniform(1000, 2200), 7000), tt, rng.uniform(-0.8, 0.8), g)
    add_centered(sig, sub_thump(0.8, 78.0, 28.0, decay=0.35, attack=0.004, drive=2.0, gain=0.55, sweep_rate=8.0), 0.03)
    out = stereo_reverb_stereo(sig, rt60=1.7, wet=0.28, dry=1.0, size=2.0, damp_hz=5200, predelay_ms=14, tail_s=0.25, seed=9101)
    finalize(out, "boss_roar.wav", fade_in=0.004, fade_out=0.18)


def make_fire_wave() -> None:
    dur_body = 1.12
    n = n_samples(dur_body)
    t = np.arange(n) / SR
    sig = np.zeros((2, n))
    env_surge = swell_env(t, 0.0, 0.30, 1.11, power_in=1.6, power_out=1.4)
    env_surge *= 0.82 + 0.18 * np.sin(2.0 * np.pi * 5.5 * t + 0.4)
    for ch in range(2):
        low = filtered_noise(n, 75, 300, 9211 + ch * 9, order=2)
        mid = filtered_noise(n, 300, 950, 9221 + ch * 7, order=2)
        high = filtered_noise(n, 950, 2700, 9231 + ch * 5, order=2)
        air = filtered_noise(n, 2700, 6800, 9241 + ch * 3, order=2)
        roar_mod = 0.78 + 0.22 * np.sin(2.0 * np.pi * 8.5 * t + 0.7 * np.sin(2.0 * np.pi * 2.3 * t + ch))
        sig[ch] += (low * 0.62 + mid * 0.56 * roar_mod + high * 0.34 * swell_env(t, 0.0, 0.32, 1.05, 1.5, 1.6)
                    + air * 0.17 * swell_env(t, 0.04, 0.36, 0.9, 1.6, 1.8)) * env_surge
    # secondary trailing tongue of flame
    sig += np.stack([noise_swell(dur_body, 180, 800, 0.45, 0.68, 1.11, gain=0.22, seed=9251 + ch, power_in=1.4, power_out=1.6)
                     for ch in (0, 1)])
    # sub whoosh + roaring crackles
    add_centered(sig, sub_thump(0.8, 64.0, 30.0, decay=0.32, attack=0.004, drive=1.5, gain=0.55, sweep_rate=8.0), 0.0)
    rng = np.random.default_rng(9260)
    for i in range(32):
        tt = rng.uniform(0.04, 0.98)
        g = rng.uniform(0.08, 0.24) * (0.6 + 0.4 * np.sin(np.pi * tt / 1.0))
        add_pan(sig, _crackle(0.14, 9300 + i * 3, rng.uniform(1300, 2600), rng.uniform(5200, 9000)), tt,
                rng.uniform(-0.85, 0.85), g)
    out = stereo_reverb_stereo(sig, rt60=1.4, wet=0.22, dry=1.0, size=1.75, damp_hz=5600, predelay_ms=12, tail_s=0.19, seed=9201)
    finalize(out, "fire_wave.wav", fade_in=0.004, fade_out=0.16)


def make_dark_cast() -> None:
    dur_body = 0.9
    t = t_array(dur_body)
    sig = np.zeros((2, n_samples(dur_body)))
    env = swell_env(t, 0.0, 0.17, 0.89, power_in=1.3, power_out=1.5)
    pulse = 0.62 + 0.38 * (0.5 + 0.5 * np.sin(2.0 * np.pi * 6.4 * t - 0.5 * np.pi)) ** 1.5
    for ch, sign in enumerate((-1.0, 1.0)):
        # descending arcane hum voices (tritone/minor cluster)
        for f0, f1, a, ph in ((620.0, 174.6, 0.62, 0.0), (932.0, 261.6, 0.42, 1.1),
                              (1244.0, 349.2, 0.26, 2.2), (466.0, 130.8, 0.34, 0.6)):
            u = np.clip(t / 0.86, 0, 1) ** 1.15
            f = f0 * (f1 / f0) ** u * (1.0 + sign * 0.0025)
            vib = 0.012 * np.sin(2.0 * np.pi * 5.6 * t + ph + sign * 0.5) * (0.4 + 0.6 * t / 0.9)
            phase = 2.0 * np.pi * np.cumsum(f * (1.0 + vib)) / SR + ph + sign * 0.3
            voice = np.sin(phase) + 0.34 * np.sin(2.0 * phase + 0.5) + 0.18 * np.sin(3.0 * phase + 1.1)
            sig[ch] += voice * a * env * pulse * 0.22
        # sub pulse
        sub = np.sin(2.0 * np.pi * 55.0 * t + sign * 0.4) * env * pulse
        sig[ch] += sub * 0.28
        # descending breathy air (band layers staged high -> low)
        sig[ch] += noise_swell(dur_body, 400, 1600, 0.0, 0.5, 0.9, gain=0.20, seed=9311 + ch * 7, power_in=1.1, power_out=1.5, order=2) * env
        sig[ch] += noise_swell(dur_body, 1200, 4200, 0.0, 0.22, 0.85, gain=0.24, seed=9321 + ch * 5, power_in=0.9, power_out=1.8)
        sig[ch] += noise_swell(dur_body, 3000, 7500, 0.0, 0.12, 0.55, gain=0.13, seed=9331 + ch * 3, power_in=0.8, power_out=2.0)
    # low ominous bell thud at cast start
    add_centered(sig, metal_tones(110.0, 0.75, [0.5, 1.0, 1.42, 2.0, 2.66, 3.5], [0.4, 1.0, 0.5, 0.42, 0.24, 0.12],
                                  [0.45, 0.4, 0.3, 0.24, 0.16, 0.1], attack=0.004, beat_hz=1.2,
                                  fm_index=1.8, fm_ratio=1.41, fm_decay=0.06, seed=9341, gain=0.22), 0.02)
    out = stereo_reverb_stereo(sig, rt60=1.8, wet=0.35, dry=1.0, size=2.0, damp_hz=5200, predelay_ms=14, tail_s=0.30, seed=9301)
    finalize(out, "dark_cast.wav", fade_in=0.005, fade_out=0.16)


def make_crossbow_fire() -> None:
    dur = 0.42
    sig = np.zeros(n_samples(dur))
    # trigger mechanism click
    add_mono(sig, noise_burst(0.08, 1600, 5600, decay=0.008, attack=0.0005, seed=9411, gain=0.45), 0.0)
    add_mono(sig, metal_tones(880.0, 0.12, [1.0, 1.45, 2.1, 2.8], [1.0, 0.6, 0.35, 0.2],
                              [0.03, 0.024, 0.017, 0.012], attack=0.0005, beat_hz=3.0,
                              fm_index=1.5, fm_ratio=1.5, fm_decay=0.008, seed=9412, gain=0.26), 0.0)
    # bowstring twang: stiff plucked string with quick pitch drop and inharmonic partials
    tt = t_array(dur)
    f_drop = 118.0 + 58.0 * np.exp(-tt * 42.0)
    ph = 2.0 * np.pi * np.cumsum(f_drop) / SR
    twang = np.zeros_like(tt)
    for k in range(1, 15):
        fk = k * np.sqrt(1.0 + 0.00045 * k * k)
        amp = 1.0 / (k ** 0.82)
        env_k = np.exp(-tt * (11.0 + 4.2 * k))
        twang += amp * env_k * np.sin(ph * fk + 0.17 * k)
    twang *= (1.0 - np.exp(-tt / 0.0012))
    twang = saturate(twang * 0.9, drive=1.8)
    sig += twang * 0.82
    # string snap noise
    sig += noise_burst(dur, 260, 1900, decay=0.022, attack=0.0008, seed=9413, gain=0.34)
    sig += sub_thump(dur, 150.0, 68.0, decay=0.038, attack=0.0015, drive=1.3, gain=0.34)
    # bolt zip through the air
    sig += noise_swell(dur, 1700, 4200, 0.015, 0.06, 0.24, gain=0.56, seed=9414, power_in=1.2, power_out=1.7)
    sig += noise_swell(dur, 3600, 8500, 0.03, 0.075, 0.2, gain=0.32, seed=9415, power_in=1.2, power_out=1.8)
    zip_t = np.maximum(tt - 0.025, 0.0)
    zip_sig = np.where(tt > 0.025, np.sin(2.0 * np.pi * (950.0 * zip_t + 14000.0 * zip_t ** 2)) * np.exp(-zip_t / 0.028) * (1.0 - np.exp(-zip_t / 0.002)), 0.0)
    sig += zip_sig * 0.16
    sig = reverb(sig, rt60=0.45, wet=0.10, dry=1.0, size=0.95, damp_hz=6500, predelay_ms=5, seed=9401)
    finalize(sig, "crossbow_fire.wav", fade_in=0.0015, fade_out=0.055)


# ===========================================================================
# AMBIENCE / MUSIC
# ===========================================================================
def slow_lfo(t: np.ndarray, seed: int, floor: float = 0.2, depth: float = 0.8, rate: float = 1.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    v = np.zeros_like(t)
    for k in range(5):
        f = rng.uniform(0.05, 0.55) * rate * (1.0 + 0.35 * k)
        v += rng.uniform(0.4, 1.0) * np.sin(2.0 * np.pi * f * t + rng.uniform(0, 2.0 * np.pi))
    v = (v - v.min()) / (v.max() - v.min() + 1e-12)
    return floor + depth * v


def make_ambient_cathedral() -> None:
    loop_s, xfade_s = 12.0, 1.6
    gen_dur = loop_s + xfade_s
    n = n_samples(gen_dur)
    t = np.arange(n) / SR
    gen = np.zeros((2, n))
    # Distant howling wind through stone arches: layered resonant bands with slow swells
    wind_bands = [
        (180, 430, 0.44, 1.0, 0.25, 0.75),
        (380, 720, 0.52, 1.15, 0.20, 0.80),
        (640, 1150, 0.34, 0.85, 0.15, 0.85),
        (1050, 1900, 0.18, 1.3, 0.10, 0.90),
        (2200, 3600, 0.065, 1.0, 0.20, 0.80),
        (4800, 9000, 0.018, 1.4, 0.25, 0.75),
    ]
    for ch in range(2):
        for bi, (lo, hi, g, rate, floor, depth) in enumerate(wind_bands):
            band = filtered_noise(n, lo, hi, 10000 + bi * 37 + ch * 113, order=2)
            lfo = slow_lfo(t, 11000 + bi * 53 + ch * 71, floor=floor, depth=depth, rate=rate)
            gen[ch] += band * lfo * g
        # Ghostly hollow resonance (narrow band moan)
        moan = filtered_noise(n, 255, 345, 12001 + ch * 29, order=3)
        moan_lfo = slow_lfo(t, 12010 + ch * 19, floor=0.02, depth=0.98, rate=0.55) ** 1.6
        gen[ch] += moan * moan_lfo * 0.30
    # Faint somber minor cathedral drone (D minor: D2 A2 D3 F3 A3) with slow breathing
    drone_notes = [(73.42, 0.34), (110.0, 0.23), (146.83, 0.22), (174.61, 0.17), (220.0, 0.11), (293.66, 0.045)]
    for ch, sign in enumerate((-1.0, 1.0)):
        for ni, (f, amp) in enumerate(drone_notes):
            wide = 0.0 if f <= 140 else 1.0
            det = f * (1.0 + sign * wide * 0.00045)
            vib = 0.0022 * np.sin(2.0 * np.pi * (3.6 + 0.18 * ni) * t + 0.4 * ni + ch * wide * 0.8)
            phase = 2.0 * np.pi * det * t + np.cumsum(vib * 2.0 * np.pi * det) / SR + sign * wide * 0.35 * (ni + 1)
            sig = np.sin(phase) + 0.20 * np.sin(2.0 * phase + 0.4) + 0.07 * np.sin(3.0 * phase + 0.9)
            lfo = slow_lfo(t, 13000 + ni * 41 + ch * 23, floor=0.35, depth=0.65, rate=0.35)
            gen[ch] += sig * lfo * amp * 0.19
        # Distant cold air bed
        bed = filtered_noise(n, 120, 900, 13501 + ch * 31, order=2)
        gen[ch] += bed * (0.72 + 0.28 * np.sin(2.0 * np.pi * 0.08 * t + ch * 1.4)) * 0.11
        # Rare far-off stone groan swell
        groan = filtered_noise(n, 90, 230, 13601 + ch * 17, order=2)
        gen[ch] += groan * slow_lfo(t, 13610 + ch * 13, floor=0.0, depth=1.0, rate=0.35) ** 2 * 0.16
    # Reverb on the full continuous generator buffer
    rev = stereo_reverb_stereo(gen, rt60=3.0, wet=0.26, dry=1.0, size=2.45, damp_hz=5200, predelay_ms=24, seed=13101)
    out = loop_crossfade(rev, loop_s, xfade_s, equal_power=True)
    finalize(out, "ambient_cathedral.wav", peak=0.74, loop=True)


def _cello_brass_note(freq: float, dur: float, seed: int, pan_sign: float = 1.0, gain: float = 1.0) -> np.ndarray:
    """Low cello/brass hybrid note for the boss drone."""
    t = t_array(dur)
    vib = 0.0024 * np.sin(2.0 * np.pi * 5.1 * t + seed * 0.7) * np.clip(t / 0.22, 0, 1)
    phase = 2.0 * np.pi * freq * (1.0 + pan_sign * 0.0009) * t + np.cumsum(vib * 2.0 * np.pi * freq) / SR
    saw = np.zeros_like(t)
    for k in range(1, 13):
        saw += (1.0 / k ** 0.95) * (1.0 if k % 2 else 0.82) * np.sin(k * phase + 0.11 * k)
    dark = fft_filter(saw, 35, 480, order=2)
    bright = fft_filter(saw, 110, 2400, order=2)
    attack = 0.016
    env = (1.0 - np.exp(-t / attack)) * np.exp(-t / 0.26)
    b_env = (1.0 - np.exp(-t / 0.010)) * np.exp(-t / 0.11)
    sub = np.sin(phase) * 0.22 + 0.10 * np.sin(0.5 * phase)
    sig = (dark * 0.50 + bright * (0.34 + 0.85 * b_env) * 1.0 + sub * 0.24) * env
    return sig * gain


def _war_drum(dur: float, f_start: float, f_end: float, decay: float, seed: int, gain: float = 1.0) -> np.ndarray:
    t = t_array(dur)
    f = f_end + (f_start - f_end) * np.exp(-t * 17.0)
    ph = 2.0 * np.pi * np.cumsum(f) / SR
    ph -= ph[0]
    body = np.sin(ph) * (1.0 - np.exp(-t / 0.005)) * np.exp(-t / decay)
    body = np.tanh(body * 1.6) / np.tanh(1.6)
    body = fft_filter(body, 30, 560, order=2)
    skin = noise_burst(dur, 45, 320, decay=decay * 0.5, attack=0.004, seed=seed, gain=1.0, order=2)
    skin = fft_filter(skin, 30, 480, order=2)
    return (body * 0.95 + skin * 0.40) * gain


def make_boss_drone() -> None:
    loop_s = 10.0
    L = n_samples(loop_s)
    t = np.arange(L) / SR
    buf = np.zeros((2, L))

    # --- Pulsing cello/brass bassline (96 BPM, 8th-note grid, 4 bars = 10s) ---
    beat = 0.625
    eighth = beat / 2.0
    bars = [
        ["D2", "D2", "D2", "D2", "D2", "D2", "Eb2", "D2"],
        ["D2", "D2", "D2", "D2", "F2", "F2", "Eb2", "D2"],
        ["D2", "D2", "D2", "D2", "Ab2", "Ab2", "G2", "F2"],
        ["F2", "F2", "Eb2", "Eb2", "D2", "D2", "C2", "D2"],
    ]
    freqs = {"D2": 73.42, "Eb2": 77.78, "F2": 87.31, "G2": 98.0, "Ab2": 103.83, "C2": 65.41}
    idx = 0
    for b, bar in enumerate(bars):
        for j, name in enumerate(bar):
            tt = idx * eighth
            accent = 1.0 if (b == 0 and j == 0) else (0.86 if j % 2 == 0 else 0.64)
            dur_note = 0.62
            for ch, sign in enumerate((-1.0, 1.0)):
                note = _cello_brass_note(freqs[name], dur_note, seed=14000 + idx * 3 + int(name[-1]), pan_sign=sign, gain=0.46 * accent)
                add_pan_wrapped(buf, note, tt, pan=(-0.35 if ch == 0 else 0.35), gain=1.0)
            # cello octave double adds midrange definition to the bassline
            oct_note = _cello_brass_note(freqs[name] * 2.0, dur_note * 0.82, seed=14050 + idx * 3 + int(name[-1]), pan_sign=1.0, gain=0.19 * accent)
            add_pan_wrapped(buf, oct_note, tt, pan=0.18, gain=1.0)
            idx += 1
    # --- Slow dark brass pad + pedal (exact periodic frequencies: multiples of 0.1 Hz) ---
    for ch, sign in enumerate((-1.0, 1.0)):
        pad = np.zeros(L)
        for f, amp, ph in ((36.7, 0.34, 0.0), (73.4, 0.32, 1.1), (110.0, 0.24, 2.0), (146.8, 0.20, 0.5),
                           (155.6, 0.12, 1.8), (207.6, 0.08, 2.6)):
            wob = 0.004 * np.sin(2.0 * np.pi * 0.3 * t + ph + ch)
            phase = 2.0 * np.pi * f * t + np.cumsum(wob * 2.0 * np.pi * f) / SR + ph + ch * 0.4
            # slow periodic swell (0.2 Hz = 2 cycles / 10 s)
            lfo = 0.55 + 0.45 * np.sin(2.0 * np.pi * (0.2 + 0.1 * (int(f) % 3)) * t + ph + ch * 1.2)
            pad += amp * lfo * (np.sin(phase) + 0.28 * np.sin(2.0 * phase + 0.4))
        dark = fft_filter(pad, 30, 620, order=2)
        buf[ch] += dark * 0.20
        # periodic circular low rumble (FFT noise is periodic over L)
        rum = filtered_noise(L, 25, 120, 14101 + ch * 13, order=2)
        rum_lfo = 0.7 + 0.3 * np.sin(2.0 * np.pi * 0.1 * t + ch * 1.3)
        buf[ch] += rum * rum_lfo * 0.085
    # --- Ritual war-drum heartbeat (lub-dub every 1.25s, wrapped tails) ---
    for k in range(8):
        base_t = (k * 1.25 + 0.02) % loop_s
        strong = 1.0 if k % 2 == 0 else 0.60
        lub = _war_drum(0.85, 84.0, 44.0, decay=0.17, seed=14200 + k * 2, gain=0.92 * strong)
        dub = _war_drum(0.75, 76.0, 42.0, decay=0.14, seed=14201 + k * 2, gain=0.68 * strong)
        add_pan_wrapped(buf, lub, base_t, pan=-0.12, gain=1.0)
        add_pan_wrapped(buf, dub, base_t + 0.19, pan=0.12, gain=1.0)
    # Ritual metallic anvil tap accents (very subtle, on bars 2 and 4 downbeats)
    for b in (1, 3):
        tt = (b * 2.5) % loop_s
        accent = metal_tones(196.0, 1.2, [1.0, 1.51, 2.07, 2.66, 3.2], [1.0, 0.5, 0.32, 0.2, 0.1],
                             [0.5, 0.36, 0.26, 0.18, 0.12], attack=0.003, beat_hz=0.8, fm_index=1.4,
                             fm_ratio=1.41, fm_decay=0.05, seed=14300 + b, gain=0.10)
        add_pan_wrapped(buf, accent, tt, pan=-0.3, gain=1.0)
    # The buffer is already exactly 10s-periodic (events wrapped, layers circular),
    # so the linear endpoint crossfade is an identity, leaving a seamless loop.
    X = n_samples(0.55)
    gen = np.concatenate([buf, buf[:, :X]], axis=1)
    out = loop_crossfade(gen, loop_s, 0.55, equal_power=False)
    finalize(out, "boss_drone.wav", peak=0.86, loop=True)


# ===========================================================================
# Registry, generation, verification
# ===========================================================================
ASSETS = [
    ("sword_swing_1.wav", make_sword_swing_1),
    ("sword_swing_2.wav", make_sword_swing_2),
    ("sword_heavy.wav", make_sword_heavy),
    ("hit_flesh.wav", make_hit_flesh),
    ("hit_armor.wav", make_hit_armor),
    ("hit_heavy.wav", make_hit_heavy),
    ("parry_chime.wav", make_parry_chime),
    ("riposte_impact.wav", make_riposte_impact),
    ("block_clang.wav", make_block_clang),
    ("roll_whoosh.wav", make_roll_whoosh),
    ("footstep_stone.wav", make_footstep_stone),
    ("estus_drink.wav", make_estus_drink),
    ("soul_absorb.wav", make_soul_absorb),
    ("bonfire_lit.wav", make_bonfire_lit),
    ("bonfire_loop.wav", make_bonfire_loop),
    ("lever_clank.wav", make_lever_clank),
    ("gate_open.wav", make_gate_open),
    ("fog_enter.wav", make_fog_enter),
    ("player_hurt.wav", make_player_hurt),
    ("you_died.wav", make_you_died),
    ("boss_slain.wav", make_boss_slain),
    ("bell_toll.wav", make_bell_toll),
    ("boss_roar.wav", make_boss_roar),
    ("fire_wave.wav", make_fire_wave),
    ("dark_cast.wav", make_dark_cast),
    ("crossbow_fire.wav", make_crossbow_fire),
    ("ambient_cathedral.wav", make_ambient_cathedral),
    ("boss_drone.wav", make_boss_drone),
]

EXPECTED_DURATIONS = {
    "you_died.wav": 2.8,
    "boss_slain.wav": 3.2,
    "bell_toll.wav": 2.2,
    "boss_roar.wav": 1.6,
    "bonfire_loop.wav": 4.0,
    "ambient_cathedral.wav": 12.0,
    "boss_drone.wav": 10.0,
}
LOOP_FILES = {"bonfire_loop.wav", "ambient_cathedral.wav", "boss_drone.wav"}


def generate_all() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Synthesizing {len(ASSETS)} audio assets into {OUT_DIR} ...")
    for name, fn in ASSETS:
        fn()
    print("Done.")


def verify_all() -> bool:
    """Validate all 28 WAV files: presence, format, non-silence, headroom, fades, loops."""
    ok = True
    names = [n for n, _ in ASSETS]
    problems: list[str] = []
    print(f"\nVerifying {len(names)} WAV files in {OUT_DIR} ...")
    print(f"{'file':<24} {'dur':>6} {'ch':>2} {'peak':>6} {'rms':>6} {'edge':>9} {'seam':>9}  status")
    for name in names:
        path = OUT_DIR / name
        if not path.exists():
            problems.append(f"{name}: missing")
            ok = False
            continue
        try:
            with wave.open(str(path), "rb") as w:
                ch = w.getnchannels()
                width = w.getsampwidth()
                sr = w.getframerate()
                nframes = w.getnframes()
                comptype = w.getcomptype()
                raw = w.readframes(nframes)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{name}: unreadable ({exc})")
            ok = False
            continue
        if width != 2 or comptype != "NONE" or sr != 44100 or ch not in (1, 2) or nframes <= 0:
            problems.append(f"{name}: bad format (ch={ch}, width={width}, sr={sr}, comp={comptype}, frames={nframes})")
            ok = False
            continue
        data = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
        if ch == 2:
            data = data.reshape(-1, 2).T
        else:
            data = data.reshape(1, -1)
        dur = nframes / sr
        peak = float(np.max(np.abs(data)))
        rms = float(np.sqrt(np.mean(data ** 2)))
        clipped = int(np.sum((raw_i16 := np.frombuffer(raw, dtype="<i2")) >= 32767) + np.sum(raw_i16 <= -32768))
        dc = float(np.max(np.abs(np.mean(data, axis=1))))
        edge = 0.0 if name in LOOP_FILES else max(float(np.max(np.abs(data[:, 0]))), float(np.max(np.abs(data[:, -1]))))
        # seam: last-sample -> first-sample jump versus typical sample-to-sample step
        seam_jump = float(np.max(np.abs(data[:, 0] - data[:, -1])))
        diffs = np.abs(np.diff(data, axis=1))
        typical = float(np.percentile(diffs, 99.0)) + 1e-9
        seam_ratio = seam_jump / typical
        issues = []
        if clipped > 0:
            issues.append(f"{clipped} clipped samples")
        if not (0.05 < peak < 0.90):
            issues.append(f"peak {peak:.3f} outside (0.05, 0.90)")
        if rms < 0.003:
            issues.append(f"near-silent rms {rms:.5f}")
        if dc > 0.02:
            issues.append(f"dc offset {dc:.4f}")
        if name in EXPECTED_DURATIONS:
            want = EXPECTED_DURATIONS[name]
            if abs(dur - want) > 0.06:
                issues.append(f"duration {dur:.2f}s != expected {want:.2f}s")
        if name in LOOP_FILES:
            if seam_ratio > 6.0:
                issues.append(f"loop seam jump ratio {seam_ratio:.2f}")
        else:
            if edge > 0.002:
                issues.append(f"non-zero edge {edge:.4f}")
        status = "OK" if not issues else "; ".join(issues)
        if issues:
            ok = False
            problems.extend(f"{name}: {it}" for it in issues)
        print(f"{name:<24} {dur:6.2f} {ch:>2} {peak:6.3f} {rms:6.3f} {edge:9.5f} {seam_ratio:8.2f}x  {status}")
    extra = sorted(p.name for p in OUT_DIR.glob("*.wav") if p.name not in names)
    if extra:
        problems.append(f"unexpected wav files: {', '.join(extra)}")
        ok = False
    print(f"\n{'PASS' if ok else 'FAIL'}: {len(names)} expected files, {len(list(OUT_DIR.glob('*.wav')))} total.")
    for p in problems:
        print(f"  - {p}")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="verify existing WAVs without regenerating")
    args = parser.parse_args()
    if not args.verify:
        generate_all()
    return 0 if verify_all() else 1


if __name__ == "__main__":
    sys.exit(main())
