#!/usr/bin/env python3
"""
Round 4 — Generate warm, non-fatiguing, call-and-response 16-bar family-pop
multi-stem song, seamless AAC wrap tails, SFX, and src/config/stemEnvelopes.json
for My Singing Nico.

Specs:
- 108 BPM, 4/4, 16 bars = 64 beats = 35.555556 s exact
- 44100 Hz stereo -> EXACT integer loop length: 1,568,000 samples
  (1 beat = 24,500 samples, 1 16th = 6,125 samples, 1 bar = 98,000 samples!)
- Seamless AAC circular wrap tail: +0.25 s (11,025 samples) of Bar 1 appended
  when encoding .wav -> .m4a so AudioBufferSourceNode(loopStart=0, loopEnd=35.555556)
  never hits AAC end-of-file padding!
- Warm, gentle, zero-harshness timbres (-3.5 dB comfort bell-dip 2400-5200 Hz,
  smooth <= 6500 Hz rolloff on melodic/harmonic stems, pure harmonic music-box).
- Conservative mastering: individual peaks <= -5.5 dBFS, 13-stem linear sum <= -3.2 dBFS.
- Writes src/config/stemEnvelopes.json (256 steps + debounced onsets + danceStyle).
"""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 44100
BPM = 108
BEATS_PER_BAR = 4
LOOP_BARS = 16
STEPS_PER_BAR = 16
TOTAL_STEPS = LOOP_BARS * STEPS_PER_BAR   # 256
SAMPLES_PER_16TH = SR * 60 // (BPM * 4)   # 6125 exact!
SAMPLES_PER_BEAT = SAMPLES_PER_16TH * 4   # 24500 exact!
SAMPLES_PER_BAR = SAMPLES_PER_BEAT * 4    # 98000 exact!
N = SAMPLES_PER_BAR * LOOP_BARS           # 1,568,000 exact!
DURATION = N / SR                         # 35.5555555556 s exact
WRAP_TAIL_SAMPLES = int(0.25 * SR)        # 11,025 samples (+0.25 s Bar 1 continuation)

ROOT = Path(__file__).resolve().parent.parent
OUT_STEMS = ROOT / "public" / "assets" / "audio" / "stems"
OUT_SFX = ROOT / "public" / "assets" / "audio" / "sfx"
OUT_ENVELOPES = ROOT / "src" / "config" / "stemEnvelopes.json"

DANCE_STYLES: dict[str, str] = {
    "nicolas": "lead",
    "cassiano": "bass",
    "frida": "pup",
    "isabella": "harmony",
    "hermes": "brass",
    "lia": "harmony",
    "anselmo": "lead",
    "erica": "harmony",
    "henrique": "percussion",
    "nicole": "lead",
    "laura": "lead",
    "helena": "lead",
    "tita": "percussion",
}


def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def lin_to_db(lin: float) -> float:
    if lin <= 1e-12:
        return -120.0
    return 20.0 * math.log10(lin)


def empty_stereo(length: int = N) -> np.ndarray:
    return np.zeros((length, 2), dtype=np.float64)


def add_stereo_wrapped(buf: np.ndarray, start_sample: int, clip: np.ndarray) -> None:
    L = buf.shape[0]
    m = clip.shape[0]
    s = start_sample % L
    end = s + m
    if end <= L:
        buf[s:end] += clip
    else:
        first = L - s
        buf[s:] += clip[:first]
        rem = m - first
        pos = 0
        while pos < rem:
            chunk = min(L, rem - pos)
            buf[:chunk] += clip[first + pos:first + pos + chunk]
            pos += chunk


def pan_gains(pan: float) -> tuple[float, float]:
    p = max(-1.0, min(1.0, pan))
    angle = (p + 1.0) * (math.pi * 0.25)
    return math.cos(angle), math.sin(angle)


def to_stereo(mono: np.ndarray, pan: float = 0.0) -> np.ndarray:
    l_g, r_g = pan_gains(pan)
    out = np.empty((mono.shape[0], 2), dtype=np.float64)
    out[:, 0] = mono * l_g
    out[:, 1] = mono * r_g
    return out


# ---------- Circular Frequency-Domain Filters ----------

def fft_bandpass(buf: np.ndarray, low_hz: float | None = None, high_hz: float | None = None, order: int = 2) -> np.ndarray:
    L = buf.shape[0]
    freqs = np.fft.rfftfreq(L, d=1.0 / SR)
    mask = np.ones_like(freqs, dtype=np.float64)
    if low_hz is not None and low_hz > 0:
        ratio = np.where(freqs > 0, low_hz / np.maximum(freqs, 1e-6), 1e6)
        mask *= 1.0 / np.sqrt(1.0 + np.power(ratio, 2 * order))
        mask[0] = 0.0
    if high_hz is not None and high_hz > 0:
        ratio = freqs / max(high_hz, 1.0)
        mask *= 1.0 / np.sqrt(1.0 + np.power(ratio, 2 * order))
    if buf.ndim == 1:
        return np.fft.irfft(np.fft.rfft(buf) * mask, n=L)
    out = np.empty_like(buf)
    for ch in range(buf.shape[1]):
        out[:, ch] = np.fft.irfft(np.fft.rfft(buf[:, ch]) * mask, n=L)
    return out


def fft_comfort_eq(buf: np.ndarray, dip_db: float = -3.5, center_hz: float = 3600.0, width_oct: float = 0.78, lp_hz: float = 6500.0) -> np.ndarray:
    """Gentle -3.5 dB ear-comfort dip across 2.4-5.2 kHz + silky lowpass rolloff."""
    L = buf.shape[0]
    freqs = np.fft.rfftfreq(L, d=1.0 / SR)
    oct_dist = np.log2(np.maximum(freqs, 20.0) / center_hz)
    bell_db = dip_db * np.exp(-0.5 * (oct_dist / width_oct) ** 2)
    mask = np.power(10.0, bell_db / 20.0)
    if lp_hz > 0:
        ratio = freqs / lp_hz
        mask *= 1.0 / np.sqrt(1.0 + np.power(ratio, 4))
    if buf.ndim == 1:
        return np.fft.irfft(np.fft.rfft(buf) * mask, n=L)
    out = np.empty_like(buf)
    for ch in range(buf.shape[1]):
        out[:, ch] = np.fft.irfft(np.fft.rfft(buf[:, ch]) * mask, n=L)
    return out


def make_reverb_ir(decay_s: float = 0.95, predelay_s: float = 0.014, damp_hz: float = 3600.0, seed: int = 101) -> np.ndarray:
    rng = np.random.default_rng(seed)
    ir_len = min(N, int((decay_s * 1.25 + predelay_s) * SR))
    ir = np.zeros((ir_len, 2), dtype=np.float64)
    pd = int(predelay_s * SR)
    t = np.arange(ir_len - pd, dtype=np.float64) / SR
    env = np.exp(-t * (6.8 / decay_s)) * (1.0 - np.exp(-t * 140.0))
    for ch in range(2):
        ir[pd:, ch] = rng.standard_normal(ir_len - pd) * env
    for ms, amp, ch in [(11, 0.30, 0), (16, 0.25, 1), (24, 0.20, 0), (31, 0.18, 1)]:
        idx = int(ms * 0.001 * SR)
        if idx < ir_len:
            ir[idx, ch] += amp
    ir = fft_bandpass(ir, low_hz=180.0, high_hz=damp_hz, order=2)
    rms = np.sqrt(np.mean(ir ** 2))
    if rms > 1e-12:
        ir /= (rms * 20.0)
    return ir


def apply_circular_reverb(buf: np.ndarray, ir: np.ndarray, wet: float = 0.16) -> np.ndarray:
    if wet <= 0.0:
        return buf
    L = buf.shape[0]
    padded = np.zeros((L, 2), dtype=np.float64)
    ir_len = min(L, ir.shape[0])
    padded[:ir_len] = ir[:ir_len]
    rev = np.empty_like(buf)
    for ch in range(2):
        rev[:, ch] = np.fft.irfft(np.fft.rfft(buf[:, ch]) * np.fft.rfft(padded[:, ch]), n=L)
    return buf * (1.0 - wet * 0.22) + rev * wet


def apply_bar_rest_mask(buf: np.ndarray, active_bars: set[int], fade_in_s: float = 0.018, tail_s: float = 0.14) -> np.ndarray:
    """
    Smoothly mute reverb/delay bleed during silent rest bars so call-and-response
    silences stay genuinely peaceful (< -45 dBFS RMS) with zero clicks!
    """
    if len(active_bars) >= LOOP_BARS:
        return buf
    env = np.zeros(N, dtype=np.float64)
    fade_in = int(fade_in_s * SR)
    tail = int(tail_s * SR)
    for bar in range(LOOP_BARS):
        if bar in active_bars:
            s = bar * SAMPLES_PER_BAR
            e = s + SAMPLES_PER_BAR
            env[s:e] = 1.0
            # Soft ramp in if previous bar was silent
            if ((bar - 1) % LOOP_BARS) not in active_bars:
                fi = min(fade_in, SAMPLES_PER_BAR // 4)
                env[s:s + fi] = 0.5 * (1.0 - np.cos(math.pi * np.linspace(0.0, 1.0, fi)))
            # Short clean reverb release tail tucked tightly inside end of active bar
            if ((bar + 1) % LOOP_BARS) not in active_bars:
                fo = min(tail, SAMPLES_PER_BAR // 4)
                env[e - fo:e] = 0.5 * (1.0 + np.cos(math.pi * np.linspace(0.0, 1.0, fo)))
    return buf * env[:, None]


def soft_sat(x: np.ndarray, drive: float = 1.15) -> np.ndarray:
    return np.tanh(x * drive) / math.tanh(drive)


# ---------- Envelopes ----------

def adsr(length: int, attack_s: float, decay_s: float, sustain: float, release_s: float) -> np.ndarray:
    t = np.arange(length, dtype=np.float64) / SR
    dur = length / SR
    a = max(0.001, attack_s)
    r = max(0.002, release_s)
    d = max(0.002, decay_s)
    env = np.empty(length, dtype=np.float64)
    rel_start = max(a, dur - r)
    m_a = t < a
    env[m_a] = 0.5 * (1.0 - np.cos(math.pi * t[m_a] / a))
    m_ds = (t >= a) & (t < rel_start)
    dt = t[m_ds] - a
    env[m_ds] = sustain + (1.0 - sustain) * np.exp(-dt * (4.0 / d))
    m_r = t >= rel_start
    if np.any(m_r):
        s_val = sustain + (1.0 - sustain) * math.exp(-max(0.0, rel_start - a) * (4.0 / d))
        rt = (t[m_r] - rel_start) / max(1e-6, dur - rel_start)
        env[m_r] = s_val * (0.5 * (1.0 + np.cos(math.pi * np.clip(rt, 0.0, 1.0))))
    return env


def perc_env(length: int, attack_s: float, decay_s: float) -> np.ndarray:
    t = np.arange(length, dtype=np.float64) / SR
    a = max(0.0008, attack_s)
    env = (1.0 - np.exp(-t / (a * 0.4))) * np.exp(-t / max(0.004, decay_s))
    fade = min(length // 4, int(0.006 * SR))
    if fade > 0:
        env[-fade:] *= np.linspace(1.0, 0.0, fade)
    return env


# ---------- Warm, Gentle, Non-Fatiguing Instrument Synthesizers ----------

def synth_marimba(freq: float, dur_s: float, vel: float = 0.9) -> np.ndarray:
    """Warm wooden rosewood marimba — rounded mellow wooden pop, zero harshness."""
    length = max(64, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    body = (
        np.sin(2 * math.pi * freq * t) * np.exp(-t / (0.30 + 0.06 * (440 / max(freq, 120))))
        + 0.24 * np.sin(2 * math.pi * freq * 3.99 * t) * np.exp(-t / 0.045)
        + 0.12 * np.sin(2 * math.pi * freq * 2.0 * t) * np.exp(-t / 0.14)
    )
    rng = np.random.default_rng(int(freq * 13) % 9999)
    click_len = min(length, int(0.009 * SR))
    click = rng.standard_normal(click_len) * np.exp(-np.arange(click_len) / (0.002 * SR))
    sig = body * (1.0 - np.exp(-t / 0.0028))
    sig[:click_len] += click * 0.06
    fade = min(length // 4, int(0.02 * SR))
    sig[-fade:] *= np.linspace(1.0, 0.0, fade)
    return sig * vel * 0.72


def synth_mellow_bell_flute(freq: float, dur_s: float, vel: float = 0.55) -> np.ndarray:
    """Soft rounded bell-flute layer complementing Nico's marimba (pure 1x/2x/3x harmonics)."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    vib = 1.0 + 0.004 * np.clip((t - 0.10) / 0.18, 0.0, 1.0) * np.sin(2 * math.pi * 5.0 * t)
    scoop = 1.0 - 0.018 * np.exp(-t / 0.028)
    phase = 2 * math.pi * np.cumsum(freq * scoop * vib) / SR
    sig = (
        np.sin(phase)
        + 0.22 * np.sin(2 * phase) * np.exp(-t / 0.28)
        + 0.05 * np.sin(3 * phase) * np.exp(-t / 0.16)
    )
    env = adsr(length, 0.028, 0.14, 0.68, min(0.09, dur_s * 0.32))
    return sig * env * vel * 0.42


def synth_bass(freq: float, dur_s: float, vel: float = 0.9) -> np.ndarray:
    """Warm round flatwound tropical electric bass."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    pf = freq * (1.0 + 0.012 * np.exp(-t / 0.016))
    phase = 2 * math.pi * np.cumsum(pf) / SR
    sig = (
        1.00 * np.sin(phase) * np.exp(-t / (dur_s * 1.15))
        + 0.38 * np.sin(2 * phase) * np.exp(-t / (dur_s * 0.58))
        + 0.14 * np.sin(3 * phase) * np.exp(-t / 0.14)
        + 0.05 * np.sin(4 * phase) * np.exp(-t / 0.06)
    )
    env = adsr(length, 0.008, 0.14, 0.64, min(0.05, dur_s * 0.25))
    return soft_sat(sig * env * vel * 0.72, 1.18)


def synth_frida_bark(freq: float, dur_s: float = 0.20, vel: float = 0.9, kind: str = "woof", seed: int = 7) -> np.ndarray:
    """
    Adorable clean warm pitched puppy 'woof! / yap-yap!' (180-520 Hz body,
    minimal breath hiss, zero harshness!).
    """
    rng = np.random.default_rng(seed)
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR

    if kind == "yap":
        pitch_curve = freq * (0.94 + 0.30 * np.sin(math.pi * np.clip(t / (dur_s * 0.76), 0.0, 1.0)))
        f1, f2 = 520.0, 1080.0
        breath_amt = 0.07
    else:
        pitch_curve = freq * (0.90 + 0.24 * np.exp(-t / 0.052) - 0.16 * (t / dur_s))
        f1, f2 = 360.0, 780.0
        breath_amt = 0.09

    phase = 2 * math.pi * np.cumsum(pitch_curve) / SR
    voice = np.zeros(length, dtype=np.float64)
    for h in range(1, 9):
        hf = freq * h
        r = (
            math.exp(-((hf - f1) / 210.0) ** 2)
            + 0.62 * math.exp(-((hf - f2) / 270.0) ** 2)
        )
        voice += (0.28 + r) * (1.0 / (h ** 0.95)) * np.sin(h * phase)

    noise = rng.standard_normal(length)
    breath = fft_bandpass(noise, low_hz=420.0, high_hz=1700.0, order=2)
    breath_env = np.exp(-((t - 0.020) / 0.028) ** 2) * 0.7
    env = (1.0 - np.exp(-t / 0.010)) * np.exp(-t / (dur_s * 0.38))
    fade = min(length // 4, int(0.022 * SR))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)

    return soft_sat((voice * 0.78 + breath * breath_env * breath_amt) * env * vel * 0.85, 1.12)


def synth_paw_tap(pitch: float = 165.0, vel: float = 0.58, seed: int = 11) -> np.ndarray:
    rng = np.random.default_rng(seed)
    length = int(0.095 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    f = pitch * (1.0 + 0.85 * np.exp(-t / 0.014))
    body = np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t / 0.036)
    click = fft_bandpass(rng.standard_normal(length), low_hz=500, high_hz=1800, order=2) * np.exp(-t / 0.010)
    return (body * 0.85 + click * 0.14) * vel * 0.68


def synth_kalimba(freq: float, dur_s: float, vel: float = 0.8) -> np.ndarray:
    """Woody thumb-kalimba tine (warm resonant fundamental + gentle 2x/3x)."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    sig = (
        1.00 * np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.38)
        + 0.28 * np.sin(2 * math.pi * freq * 2.0 * t) * np.exp(-t / 0.19)
        + 0.08 * np.sin(2 * math.pi * freq * 3.0 * t) * np.exp(-t / 0.10)
    )
    env = 1.0 - np.exp(-t / 0.004)
    fade = min(length // 4, int(0.025 * SR))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)
    return sig * env * vel * 0.55


def synth_baritone_brass(freq: float, dur_s: float, vel: float = 0.82) -> np.ndarray:
    """Warm jolly muted baritone horn / flugelhorn (150-392 Hz sweet spot!)."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    vib = 1.0 + 0.003 * np.clip((t - 0.14) / 0.22, 0.0, 1.0) * np.sin(2 * math.pi * 4.8 * t)
    scoop = 1.0 - 0.012 * np.exp(-t / 0.024)
    phase = 2 * math.pi * np.cumsum(freq * scoop * vib) / SR
    bloom = 0.35 + 0.65 * (1.0 - np.exp(-t / 0.05)) * np.exp(-t / max(0.28, dur_s * 1.15))
    sig = np.zeros(length, dtype=np.float64)
    for h in range(1, 7):
        h_env = bloom ** (max(0.0, h - 2) * 0.6)
        amp = (1.0 / (h ** 1.18)) * h_env
        if h == 2:
            amp *= 1.12
        sig += amp * np.sin(h * phase)
    env = adsr(length, 0.032, 0.11, 0.72, min(0.10, dur_s * 0.35))
    return soft_sat(sig * env * vel * 0.56, 1.14)


def synth_rhodes(freq: float, dur_s: float, vel: float = 0.72) -> np.ndarray:
    """Velvety warm Rhodes electric piano chord note."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    mod = 0.35 * np.exp(-t / 0.09) * np.sin(2 * math.pi * freq * t)
    body = np.sin(2 * math.pi * freq * t + mod * 0.45) * np.exp(-t / (dur_s * 1.45))
    tine = 0.16 * np.sin(2 * math.pi * freq * 3.0 * t) * np.exp(-t / 0.11)
    env = adsr(length, 0.010, 0.22, 0.70, min(0.15, dur_s * 0.28))
    return (body + tine) * env * vel * 0.36


def synth_clarinet(freq: float, dur_s: float, vel: float = 0.76) -> np.ndarray:
    """Warm woody clarinet/subtle musette accordion (G3-E5, gentle 1.0018 detune max!)."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    vib = 1.0 + 0.0038 * np.clip((t - 0.12) / 0.18, 0.0, 1.0) * np.sin(2 * math.pi * 5.2 * t)
    p1 = 2 * math.pi * np.cumsum(freq * vib) / SR
    p2 = 2 * math.pi * np.cumsum(freq * 1.0018 * vib) / SR
    sig = np.zeros(length, dtype=np.float64)
    # Odd-dominant woody clarinet warmth
    for h, w in [(1, 1.0), (2, 0.18), (3, 0.36), (4, 0.07), (5, 0.12)]:
        sig += w * (0.64 * np.sin(h * p1) + 0.36 * np.sin(h * p2))
    env = adsr(length, 0.028, 0.09, 0.78, min(0.08, dur_s * 0.3))
    return soft_sat(sig * env * vel * 0.42, 1.08)


def synth_harp(freq: float, dur_s: float, vel: float = 0.74) -> np.ndarray:
    """Lush warm nylon harp string."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    sig = (
        1.00 * np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.78)
        + 0.34 * np.sin(2 * math.pi * freq * 2.0 * t) * np.exp(-t / 0.40)
        + 0.12 * np.sin(2 * math.pi * freq * 3.0 * t) * np.exp(-t / 0.20)
    )
    env = 1.0 - np.exp(-t / 0.005)
    fade = min(length // 4, int(0.03 * SR))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)
    return sig * env * vel * 0.48


def synth_pan_flute(freq: float, dur_s: float, vel: float = 0.78, seed: int = 33) -> np.ndarray:
    """Warm wooden pan-flute (soft breathy envelope, zero piercing sine whistle!)."""
    rng = np.random.default_rng(seed)
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    scoop = 1.0 - 0.022 * np.exp(-t / 0.030)
    vib = 1.0 + 0.005 * np.clip((t - 0.10) / 0.18, 0.0, 1.0) * np.sin(2 * math.pi * 5.0 * t)
    phase = 2 * math.pi * np.cumsum(freq * scoop * vib) / SR
    tone = np.sin(phase) + 0.20 * np.sin(2 * phase) + 0.06 * np.sin(3 * phase)
    breath = fft_bandpass(rng.standard_normal(length), low_hz=max(500, freq * 0.9), high_hz=min(3400, freq * 2.8), order=2)
    breath_env = 0.11 * np.exp(-t / 0.065) + 0.030
    env = adsr(length, 0.038, 0.10, 0.80, min(0.11, dur_s * 0.32))
    return (tone * 0.88 + breath * breath_env) * env * vel * 0.46


def synth_funk_pluck(freq: float, dur_s: float, vel: float = 0.74) -> np.ndarray:
    """Warm crisp syncopated off-beat funk-pluck skank."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    phase = 2 * math.pi * freq * t
    brightness = np.exp(-t / 0.065)
    sig = np.zeros(length, dtype=np.float64)
    for h in range(1, 7):
        sig += (1.0 / (h ** 1.15)) * (brightness ** (max(0, h - 1) * 0.55)) * np.sin(h * phase)
    env = perc_env(length, 0.004, max(0.065, dur_s * 0.52))
    return soft_sat(sig * env * vel * 0.50, 1.10)


def synth_music_box(freq: float, dur_s: float, vel: float = 0.78) -> np.ndarray:
    """Sweet warm music-box / celesta — PURE harmonic 1x, 2x, 3x partials ONLY (zero clang!)."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    sig = (
        1.00 * np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.50)
        + 0.26 * np.sin(2 * math.pi * freq * 2.0 * t) * np.exp(-t / 0.22)
        + 0.09 * np.sin(2 * math.pi * freq * 3.0 * t) * np.exp(-t / 0.11)
    )
    env = 1.0 - np.exp(-t / 0.003)
    fade = min(length // 4, int(0.025 * SR))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)
    return sig * env * vel * 0.44


def synth_choir_pad(freq: float, dur_s: float, vel: float = 0.6) -> np.ndarray:
    """Warm low velvety 'ooh' choir pad (< 2200 Hz)."""
    length = max(256, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    sig = np.zeros(length, dtype=np.float64)
    for detune in (-0.0024, 0.0, 0.0026):
        vib = 1.0 + 0.0025 * np.sin(2 * math.pi * (4.4 + detune * 120) * t)
        phase = 2 * math.pi * np.cumsum(freq * (1.0 + detune) * vib) / SR
        for h in range(1, 6):
            hf = freq * h
            f_gain = (
                1.0 * math.exp(-((hf - 360) / 190) ** 2)
                + 0.55 * math.exp(-((hf - 780) / 260) ** 2)
            )
            sig += (0.20 + f_gain) * (1.0 / (h ** 1.25)) * np.sin(h * phase)
    env = adsr(length, 0.28, 0.28, 0.85, 0.34)
    return sig * env * vel * 0.13


# ---------- Warm Percussion Synthesizers ----------

def synth_soft_kick(vel: float = 0.82) -> np.ndarray:
    length = int(0.24 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    f = 54.0 + 88.0 * np.exp(-t / 0.024)
    body = np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t / 0.115)
    thump = np.sin(2 * math.pi * 165 * t) * np.exp(-t / 0.015) * 0.18
    return soft_sat((body + thump) * (1.0 - np.exp(-t / 0.003)) * vel * 0.82, 1.18)


def synth_conga(freq: float, dur_s: float = 0.22, slap: bool = False, vel: float = 0.78, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    length = int(dur_s * SR)
    t = np.arange(length, dtype=np.float64) / SR
    pf = freq * (1.0 + (0.55 if slap else 0.32) * np.exp(-t / 0.013))
    body = np.sin(2 * math.pi * np.cumsum(pf) / SR) * np.exp(-t / (0.072 if slap else 0.115))
    over = 0.20 * np.sin(2 * math.pi * freq * 1.58 * t) * np.exp(-t / 0.04)
    n = fft_bandpass(rng.standard_normal(length), low_hz=650, high_hz=2800, order=2)
    snap = n * np.exp(-t / (0.015 if slap else 0.009)) * (0.34 if slap else 0.12)
    return soft_sat((body + over + snap) * (1.0 - np.exp(-t / 0.0018)) * vel * 0.74, 1.12)


def synth_woodblock(freq: float = 1120.0, vel: float = 0.55) -> np.ndarray:
    """Warm hollow woodblock rim tap (soft, non-piercing)."""
    length = int(0.085 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    sig = (
        np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.019)
        + 0.28 * np.sin(2 * math.pi * freq * 1.48 * t) * np.exp(-t / 0.010)
    )
    return sig * (1.0 - np.exp(-t / 0.0015)) * vel * 0.45


def synth_soft_shaker(vel: float = 0.40, accent: bool = False, seed: int = 5) -> np.ndarray:
    """Warm brushed shaker (< 5200 Hz — silky, zero ear fatigue)."""
    rng = np.random.default_rng(seed)
    length = int(0.085 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    filt = fft_bandpass(rng.standard_normal(length), low_hz=2100, high_hz=4900, order=2)
    env = (1.0 - np.exp(-t / (0.008 if accent else 0.014))) * np.exp(-t / (0.025 if accent else 0.019))
    return filt * env * vel * (0.85 if accent else 0.58)


# ---------- 16-Bar Chord Progression ----------
CHORDS: list[tuple[str, int, list[int]]] = [
    ("Cmaj7", 48, [60, 64, 67, 71]),  # 0
    ("Am7",   45, [57, 60, 64, 67]),  # 1
    ("Fmaj7", 41, [57, 60, 64, 65]),  # 2
    ("G6",    43, [55, 59, 62, 64]),  # 3
    ("Cmaj7", 48, [60, 64, 67, 71]),  # 4
    ("Em7",   40, [59, 62, 64, 67]),  # 5
    ("Fmaj7", 41, [57, 60, 64, 65]),  # 6
    ("G7",    43, [55, 60, 62, 65]),  # 7 (sus4 -> 7)
    ("Fmaj7", 41, [57, 60, 64, 69]),  # 8 (chorus)
    ("G6",    43, [59, 62, 64, 67]),  # 9
    ("Em7",   40, [59, 62, 64, 67]),  # 10
    ("Am7",   45, [57, 60, 64, 67]),  # 11
    ("Dm7",   50, [57, 60, 62, 65]),  # 12 (breakdown)
    ("Em7",   40, [59, 62, 64, 67]),  # 13
    ("Fmaj7", 41, [57, 60, 64, 65]),  # 14 (turnaround)
    ("G13",   43, [55, 59, 64, 65]),  # 15
]


def chord_at(bar: int, beat_in_bar: float = 0.0) -> list[int]:
    if bar == 7 and beat_in_bar >= 2.0:
        return [55, 59, 62, 65]
    return CHORDS[bar][2]


def s16(bar: int, step_in_bar: int) -> int:
    return (bar * 16 + step_in_bar) * SAMPLES_PER_16TH


def s16_dur(steps: float) -> float:
    return (steps * SAMPLES_PER_16TH) / SR


# ---------- 13 Distinct Call-and-Response Stems ----------

def build_nicolas(ir_room: np.ndarray) -> np.ndarray:
    """1. Nico: Warm rosewood marimba + mellow bell-flute lead (C4-A5, max C6).
    Active: Bars 0-1 (call 1), 4-5 (call 2), 8-11 (chorus), 14-15 (turnaround).
    Silent rest: Bars 2-3, 6-7, 12-13 (6 quiet bars!)."""
    active_bars = {0, 1, 4, 5, 8, 9, 10, 11, 14, 15}
    buf = empty_stereo()
    melody = [
        # Bars 0-1: bouncy sunny opening call ("pa-ra-pa, pa-ra-pa-pa!")
        (0, 0,  64, 2.0, 0.92), (0, 2,  67, 1.8, 0.86), (0, 4,  72, 2.5, 0.96),
        (0, 7,  71, 1.5, 0.82), (0, 9,  67, 2.5, 0.88), (0, 12, 64, 2.0, 0.84), (0, 14, 67, 2.0, 0.86),
        (1, 0,  69, 2.5, 0.94), (1, 3,  64, 1.5, 0.82), (1, 6,  67, 2.0, 0.88),
        (1, 8,  72, 2.8, 0.96), (1, 12, 67, 2.0, 0.84), (1, 14, 64, 2.0, 0.82),

        # Bars 4-5: playful second call lifting higher!
        (4, 0,  67, 2.0, 0.92), (4, 2,  72, 2.0, 0.96), (4, 4,  71, 2.0, 0.90), (4, 6,  67, 2.0, 0.86),
        (4, 8,  64, 2.5, 0.88), (4, 11, 67, 2.0, 0.86), (4, 14, 69, 2.0, 0.90),
        (5, 0,  71, 3.0, 0.96), (5, 4,  67, 2.0, 0.86), (5, 6,  64, 2.0, 0.84),
        (5, 8,  67, 2.0, 0.88), (5, 10, 71, 2.8, 0.94),

        # Bars 8-11: BIG JOYFUL FAMILY CHORUS! (max C6 = 84)
        (8, 0,  72, 2.5, 0.98), (8, 3,  69, 1.5, 0.88), (8, 5,  67, 2.0, 0.92),
        (8, 8,  69, 2.0, 0.94), (8, 10, 72, 2.0, 0.96), (8, 12, 76, 3.0, 1.00),
        (9, 0,  74, 2.5, 0.96), (9, 3,  71, 1.5, 0.88), (9, 5,  67, 2.0, 0.90),
        (9, 8,  71, 2.0, 0.92), (9, 10, 74, 2.0, 0.94), (9, 12, 71, 2.5, 0.90),
        (10, 0, 71, 2.0, 0.92), (10, 2, 67, 2.0, 0.88), (10, 4, 71, 2.0, 0.92), (10, 6, 74, 2.0, 0.96),
        (10, 8, 72, 3.0, 0.96), (10, 12, 67, 2.0, 0.88), (10, 14, 64, 2.0, 0.86),
        (11, 0, 69, 2.5, 0.94), (11, 3, 67, 1.5, 0.86), (11, 5, 64, 2.0, 0.88),
        (11, 8, 60, 2.0, 0.86), (11, 10, 64, 2.0, 0.90), (11, 12, 67, 3.0, 0.94),

        # Bars 14-15: joyous grand turnaround back to Bar 0
        (14, 0, 65, 2.0, 0.92), (14, 2, 69, 2.0, 0.94), (14, 4, 67, 2.0, 0.90), (14, 6, 69, 2.0, 0.94),
        (14, 8, 72, 3.0, 0.96), (14, 12, 69, 2.0, 0.88), (14, 14, 67, 2.0, 0.86),
        (15, 0, 67, 2.0, 0.92), (15, 2, 71, 2.0, 0.94), (15, 4, 74, 2.0, 0.96), (15, 6, 71, 2.0, 0.88),
        (15, 8, 67, 2.0, 0.90), (15, 10, 64, 2.0, 0.88), (15, 12, 62, 1.8, 0.84), (15, 14, 67, 2.0, 0.92),
    ]
    for bar, step, midi, dur_st, vel in melody:
        # Rosewood marimba body + gentle bell-flute one octave warmer inside C4-A5
        f = midi_to_hz(midi + 12)
        dur_s = s16_dur(dur_st)
        m_sig = synth_marimba(f, dur_s + 0.14, vel)
        fl_sig = synth_mellow_bell_flute(midi_to_hz(midi), dur_s + 0.06, vel * 0.52)
        add_stereo_wrapped(buf, s16(bar, step), to_stereo(m_sig, -0.08))
        add_stereo_wrapped(buf, s16(bar, step), to_stereo(fl_sig, 0.08))

    buf = fft_bandpass(buf, low_hz=190.0, high_hz=4800.0, order=2)
    buf = fft_comfort_eq(buf, dip_db=-3.5, center_hz=3500.0, lp_hz=4800.0)
    buf = apply_circular_reverb(buf, ir_room, wet=0.14)
    return apply_bar_rest_mask(buf, active_bars)


def build_cassiano() -> np.ndarray:
    """2. Cassiano (Dad): Warm bouncy root-fifth bass (< 620 Hz).
    Silent rest: Bars 12-13 breakdown! (2 quiet bars)."""
    active_bars = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 14, 15}
    buf = empty_stereo()
    for bar in sorted(active_bars):
        cname, root, _ = CHORDS[bar]
        fifth = root + 7
        octave = root + 12
        third = root + (3 if ("m7" in cname and cname != "Cmaj7") else 4)
        if bar in (8, 9, 10, 11):
            pattern = [
                (0, root, 3.0, 0.98), (3, fifth, 2.0, 0.78), (6, octave, 2.0, 0.88),
                (8, root, 3.0, 0.94), (11, third, 1.5, 0.76), (13, fifth, 2.5, 0.86),
            ]
        elif bar == 7:
            pattern = [
                (0, root, 3.0, 0.96), (4, root + 5, 2.0, 0.80), (6, fifth, 2.0, 0.86),
                (8, root, 2.5, 0.94), (11, third, 2.0, 0.84), (14, fifth, 2.0, 0.90),
            ]
        elif bar == 15:
            pattern = [
                (0, root, 3.0, 0.96), (3, fifth, 2.0, 0.82), (6, root + 9, 2.0, 0.86),
                (8, fifth, 2.0, 0.88), (10, root + 4, 2.0, 0.82), (12, root + 2, 2.0, 0.82), (14, root, 2.0, 0.92),
            ]
        else:
            pattern = [
                (0, root, 3.2, 0.96), (3, octave, 1.8, 0.72), (6, fifth, 2.0, 0.84),
                (8, root, 2.8, 0.92), (11, fifth, 1.8, 0.76), (14, octave if bar % 2 == 0 else root + 2, 2.0, 0.80),
            ]
        for step, midi, dur_st, vel in pattern:
            m = midi
            while m < 40:
                m += 12
            while m > 56:
                m -= 12
            sig = synth_bass(midi_to_hz(m), s16_dur(dur_st) + 0.04, vel)
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(sig, 0.0))
    buf = fft_bandpass(buf, low_hz=45.0, high_hz=620.0, order=2)
    return apply_bar_rest_mask(buf, active_bars, fade_in_s=0.015, tail_s=0.14)


def build_frida(ir_room: np.ndarray) -> np.ndarray:
    """3. Frida (#13 Mascot Pup!): Adorable warm pitched 'woof! / yap-yap!' answers + paw taps.
    Active: Bars 2-3 (answer 1), 6-7 (pickup), 8 & 10 (chorus beat-4 bark), 14-15 (turnaround).
    Silent rest: Bars 0-1, 4-5, 9, 11, 12-13 (8 quiet bars!)."""
    active_bars = {2, 3, 6, 7, 8, 10, 14, 15}
    buf = empty_stereo()

    for bar in (2, 3):
        # Answer 1: "woof! ... woof-woof!" + bouncy paw taps
        for st, pitch, vel in [(0, 160, 0.56), (6, 190, 0.42), (8, 165, 0.52)]:
            add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_paw_tap(pitch, vel, seed=bar * 17 + st), 0.14))
        if bar == 2:
            add_stereo_wrapped(buf, s16(2, 4), to_stereo(synth_frida_bark(262.0, 0.22, 0.92, "woof", seed=201), 0.16))
            add_stereo_wrapped(buf, s16(2, 12), to_stereo(synth_frida_bark(330.0, 0.21, 0.88, "woof", seed=202), 0.18))
        else:
            add_stereo_wrapped(buf, s16(3, 4), to_stereo(synth_frida_bark(294.0, 0.20, 0.88, "woof", seed=301), 0.16))
            add_stereo_wrapped(buf, s16(3, 10), to_stereo(synth_frida_bark(392.0, 0.17, 0.86, "yap", seed=302), 0.20))
            add_stereo_wrapped(buf, s16(3, 13), to_stereo(synth_frida_bark(440.0, 0.17, 0.90, "yap", seed=303), 0.12))

    # Bars 6-7: excited "boof! yap-yap! boof!" pickup
    add_stereo_wrapped(buf, s16(6, 0), to_stereo(synth_paw_tap(168, 0.56, seed=61), 0.12))
    add_stereo_wrapped(buf, s16(6, 4), to_stereo(synth_frida_bark(262.0, 0.22, 0.92, "woof", seed=601), 0.16))
    add_stereo_wrapped(buf, s16(6, 10), to_stereo(synth_frida_bark(392.0, 0.17, 0.85, "yap", seed=602), 0.20))
    add_stereo_wrapped(buf, s16(6, 13), to_stereo(synth_frida_bark(440.0, 0.16, 0.88, "yap", seed=603), 0.14))
    add_stereo_wrapped(buf, s16(7, 4), to_stereo(synth_frida_bark(294.0, 0.22, 0.92, "woof", seed=701), 0.16))
    add_stereo_wrapped(buf, s16(7, 12), to_stereo(synth_frida_bark(392.0, 0.20, 0.95, "woof", seed=702), 0.16))

    # Chorus beat-4 barks in Bars 8 & 10 ONLY (rests 9 & 11!)
    add_stereo_wrapped(buf, s16(8, 12), to_stereo(synth_frida_bark(349.0, 0.20, 0.92, "woof", seed=801), 0.16))
    add_stereo_wrapped(buf, s16(10, 12), to_stereo(synth_frida_bark(330.0, 0.19, 0.92, "woof", seed=1001), 0.16))

    # Grand turnaround Bars 14-15: "woof-woof-yip!"
    add_stereo_wrapped(buf, s16(14, 4), to_stereo(synth_frida_bark(262.0, 0.21, 0.88, "woof", seed=1401), 0.16))
    add_stereo_wrapped(buf, s16(14, 12), to_stereo(synth_frida_bark(349.0, 0.20, 0.90, "woof", seed=1402), 0.18))
    add_stereo_wrapped(buf, s16(15, 4), to_stereo(synth_frida_bark(294.0, 0.20, 0.90, "woof", seed=1501), 0.16))
    add_stereo_wrapped(buf, s16(15, 8), to_stereo(synth_frida_bark(349.0, 0.19, 0.88, "woof", seed=1502), 0.18))
    add_stereo_wrapped(buf, s16(15, 12), to_stereo(synth_frida_bark(440.0, 0.18, 0.95, "yap", seed=1503), 0.14))

    buf = fft_bandpass(buf, low_hz=120.0, high_hz=2400.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.12)
    return apply_bar_rest_mask(buf, active_bars, fade_in_s=0.015, tail_s=0.18)


def build_isabella(ir_lush: np.ndarray) -> np.ndarray:
    """4. Isabella: Woody thumb-kalimba arpeggio answers.
    Active: Bars 2-3 (answer 1), 6-7 (pickup), 8-11 (chorus), 12-13 (breakdown).
    Silent rest: Bars 0-1, 4-5, 14-15 (6 quiet bars!)."""
    active_bars = {2, 3, 6, 7, 8, 9, 10, 11, 12, 13}
    buf = empty_stereo()
    for bar in sorted(active_bars):
        chord = chord_at(bar, 0.0)
        arp = [chord[0], chord[1], chord[2], chord[3], chord[2], chord[1], chord[3], chord[0] + 12]
        for i, midi in enumerate(arp):
            st = i * 2
            if bar == 7 and i >= 4:
                midi = chord_at(bar, 2.0)[i % 4]
            # Keep warm thumb-kalimba register (C4-G5)
            m = midi
            while m > 79:
                m -= 12
            pan = -0.32 if i % 2 == 0 else 0.32
            vel = 0.80 if i in (0, 4) else 0.62
            add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_kalimba(midi_to_hz(m), 0.56, vel), pan))
    buf = fft_bandpass(buf, low_hz=240.0, high_hz=4200.0, order=2)
    buf = fft_comfort_eq(buf, dip_db=-3.5, center_hz=3500.0, lp_hz=4200.0)
    buf = apply_circular_reverb(buf, ir_lush, wet=0.18)
    return apply_bar_rest_mask(buf, active_bars)


def build_hermes(ir_room: np.ndarray) -> np.ndarray:
    """5. Hermes (Grandpa): Warm baritone brass 'pah-pa-daaah!' (150-392 Hz, < 1800 Hz).
    Active: Bars 2-3 (answer 1), 6-7 (turnaround lift), 8-11 (chorus cushions), 14-15 (turnaround).
    Silent rest: Bars 0-1, 4-5, 12-13 (6 quiet bars!)."""
    active_bars = {2, 3, 6, 7, 8, 9, 10, 11, 14, 15}
    buf = empty_stereo()
    stabs = [
        # Bars 2-3: signature warm "pah-pa-daaah!"
        (2, 0, [53, 57], 1.8, 0.84), (2, 3, [53, 60], 1.6, 0.78), (2, 6, [57, 60], 4.0, 0.90),
        (3, 0, [55, 59], 1.8, 0.86), (3, 3, [55, 62], 1.6, 0.80), (3, 6, [59, 64], 4.0, 0.92),
        # Bars 6-7: turnaround lift
        (6, 4, [53, 60], 2.0, 0.84), (6, 10, [57, 60], 3.0, 0.88),
        (7, 0, [55, 60], 2.5, 0.88), (7, 8, [55, 59], 2.5, 0.86), (7, 12, [59, 62], 3.0, 0.92),
        # Bars 8-11: warm chorus downbeat cushions
        (8, 0, [53, 57, 60], 4.5, 0.86), (9, 0, [55, 59, 62], 4.5, 0.88),
        (10, 0, [52, 55, 59], 4.5, 0.86), (11, 0, [57, 60, 64], 4.5, 0.88),
        # Bars 14-15: turnaround
        (14, 0, [53, 60], 3.0, 0.86), (14, 8, [57, 60], 3.0, 0.84),
        (15, 0, [55, 59], 2.5, 0.88), (15, 6, [55, 62], 2.5, 0.84), (15, 11, [59, 64], 3.0, 0.90),
    ]
    for bar, step, notes, dur_st, vel in stabs:
        per = vel / math.sqrt(len(notes))
        for m in notes:
            # Keep strictly inside rich warm baritone brass (150-392 Hz -> ~D3-G4)
            mm = m
            while mm > 67:
                mm -= 12
            while mm < 50:
                mm += 12
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_baritone_brass(midi_to_hz(mm), s16_dur(dur_st) + 0.08, per), -0.30))
    buf = fft_bandpass(buf, low_hz=145.0, high_hz=1800.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.18)
    return apply_bar_rest_mask(buf, active_bars)


def build_lia(ir_room: np.ndarray) -> np.ndarray:
    """6. Lia (Grandma): Velvety Rhodes bossa-nova chord stabs.
    Active: Bars 0-3, 4-5, 8-11 (chorus).
    Silent rest: Bars 6-7, 12-15 (6 quiet bars!)."""
    active_bars = {0, 1, 2, 3, 4, 5, 8, 9, 10, 11}
    buf = empty_stereo()
    comp = [(0, 3.5, 0.88), (6, 2.0, 0.72), (10, 2.5, 0.80), (14, 2.0, 0.68)]
    for bar in sorted(active_bars):
        for step, dur_st, vel in comp:
            notes = chord_at(bar, step / 4.0)
            for idx, midi in enumerate(notes):
                strum = idx * int(0.011 * SR)
                pan = -0.25 + (idx / max(1, len(notes) - 1)) * 0.50
                sig = synth_rhodes(midi_to_hz(midi), s16_dur(dur_st) + 0.22, vel * (0.95 - idx * 0.05))
                add_stereo_wrapped(buf, s16(bar, step) + strum, to_stereo(sig, pan))
    t = np.arange(N, dtype=np.float64) / SR
    trem_rate = (BPM / 60.0) * 1.0
    buf[:, 0] *= 0.90 + 0.10 * np.sin(2 * math.pi * trem_rate * t)
    buf[:, 1] *= 0.90 + 0.10 * np.sin(2 * math.pi * trem_rate * t + math.pi)
    buf = fft_bandpass(buf, low_hz=150.0, high_hz=3600.0, order=2)
    buf = fft_comfort_eq(buf, dip_db=-3.5, center_hz=3200.0, lp_hz=3600.0)
    buf = apply_circular_reverb(buf, ir_room, wet=0.18)
    return apply_bar_rest_mask(buf, active_bars)


def build_anselmo(ir_room: np.ndarray) -> np.ndarray:
    """7. Anselmo (Grandpa): Woody clarinet/accordion counter-phrase (G3-E5, < 2800 Hz).
    Active: Bars 2-3 (answer 1), 6-7 (turnaround lift), 10-11 (chorus fill), 12-13 (breakdown lead!).
    Silent rest: Bars 0-1, 4-5, 8-9, 14-15 (8 quiet bars!)."""
    active_bars = {2, 3, 6, 7, 10, 11, 12, 13}
    buf = empty_stereo()
    phrases = [
        # Bars 2-3: jaunty answer phrase
        (2, 2, 65, 2.0), (2, 4, 69, 2.0), (2, 8, 67, 2.5), (2, 12, 64, 2.5),
        (3, 2, 62, 2.0), (3, 6, 67, 2.0), (3, 10, 64, 3.0),
        # Bars 6-7: playful turnaround lift
        (6, 0, 65, 2.0), (6, 4, 69, 2.0), (6, 8, 72, 2.8), (6, 12, 69, 2.0),
        (7, 0, 67, 2.5), (7, 4, 62, 2.0), (7, 8, 67, 2.5), (7, 12, 71, 2.5),
        # Bars 10-11: sweet chorus fill
        (10, 0, 67, 2.8), (10, 4, 64, 2.0), (10, 8, 62, 2.8), (10, 12, 67, 2.4),
        (11, 0, 64, 2.8), (11, 4, 69, 2.0), (11, 8, 60, 2.8), (11, 12, 64, 2.4),
        # Bars 12-13: cozy breakdown lead spotlight!
        (12, 0, 65, 2.5), (12, 3, 69, 2.0), (12, 6, 72, 2.5), (12, 10, 69, 2.5), (12, 14, 65, 2.0),
        (13, 0, 64, 2.5), (13, 3, 67, 2.0), (13, 6, 71, 2.5), (13, 10, 67, 2.5), (13, 14, 64, 2.0),
    ]
    for bar, step, midi, dur_st in phrases:
        add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_clarinet(midi_to_hz(midi), s16_dur(dur_st) + 0.05, 0.80), 0.28))
    buf = fft_bandpass(buf, low_hz=190.0, high_hz=2800.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.18)
    return apply_bar_rest_mask(buf, active_bars)


def build_erica(ir_lush: np.ndarray) -> np.ndarray:
    """8. Erica (Grandma): Lush warm nylon harp upward chord sweeps.
    Active: Bars 0, 2, 4, 6, 8-11 (chorus), 12-13 (breakdown).
    Silent rest: Bars 1, 3, 5, 7, 14-15 (6 quiet bars!)."""
    active_bars = {0, 2, 4, 6, 8, 9, 10, 11, 12, 13}
    buf = empty_stereo()
    for bar in sorted(active_bars):
        chord = chord_at(bar, 0.0)
        sweep = [chord[0] - 12, chord[1] - 12, chord[2] - 12, chord[0], chord[1], chord[2], chord[3]]
        for i, m in enumerate(sweep):
            off = s16(bar, 0) + i * int(0.044 * SR)
            pan = -0.40 + (i / (len(sweep) - 1)) * 0.65
            add_stereo_wrapped(buf, off, to_stereo(synth_harp(midi_to_hz(m), 0.90, 0.72), pan))
        if bar in (8, 9, 10, 11, 12, 13):
            c2 = chord_at(bar, 2.0)
            rev = [c2[3], c2[2], c2[1], c2[0]]
            for i, m in enumerate(rev):
                off = s16(bar, 10) + i * int(0.05 * SR)
                pan = 0.25 - (i / (len(rev) - 1)) * 0.60
                add_stereo_wrapped(buf, off, to_stereo(synth_harp(midi_to_hz(m), 0.78, 0.60), pan))
    buf = fft_bandpass(buf, low_hz=150.0, high_hz=4000.0, order=2)
    buf = fft_comfort_eq(buf, dip_db=-3.5, center_hz=3400.0, lp_hz=4000.0)
    buf = apply_circular_reverb(buf, ir_lush, wet=0.24)
    return apply_bar_rest_mask(buf, active_bars, fade_in_s=0.015, tail_s=0.14)


def build_henrique(ir_room: np.ndarray) -> np.ndarray:
    """9. Henrique (Uncle): Cozy conga + woodblock tumbao groove (Bars 0-15, light rim taps in breakdown 12-13!)."""
    buf = empty_stereo()
    for bar in range(LOOP_BARS):
        if bar in (12, 13):
            # Cozy gentle breakdown: woodblock rim taps ONLY!
            for st, vel in [(0, 0.50), (6, 0.44), (10, 0.48), (14, 0.42)]:
                add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_woodblock(1040 + (st % 4) * 65, vel), -0.22 if st % 4 == 0 else 0.22))
            continue

        for step, vel in [(0, 0.88), (8, 0.82)]:
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_soft_kick(vel), 0.0))

        conga_hits = [
            (0, 185, False, 0.54, -0.22),
            (2, 248, False, 0.46,  0.22),
            (4, 228, True,  0.72, -0.18),
            (7, 275, False, 0.54,  0.26),
            (10, 205, False, 0.68, -0.20),
            (12, 232, True,  0.74,  0.18),
            (14, 265, False, 0.56,  0.26),
        ]
        for step, f, slap, vel, pan in conga_hits:
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_conga(f, 0.22, slap, vel, seed=bar * 23 + step), pan))

        wb_steps = [0, 6, 10] if bar % 2 == 0 else [2, 6, 14]
        for st in wb_steps:
            add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_woodblock(1120 + (st % 2) * 80, 0.36), -0.32 if st % 4 == 0 else 0.32))

        if bar in (7, 15):
            for st, f, slap, vel in [(11, 290, False, 0.62), (13, 260, True, 0.70), (15, 215, True, 0.76)]:
                add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_conga(f, 0.16, slap, vel, seed=bar * 97 + st), 0.05))

    buf = fft_bandpass(buf, low_hz=45.0, high_hz=4800.0, order=2)
    buf = fft_comfort_eq(buf, dip_db=-3.5, center_hz=3500.0, lp_hz=4800.0)
    buf = apply_circular_reverb(buf, ir_room, wet=0.09)
    return buf


def build_nicole(ir_lush: np.ndarray) -> np.ndarray:
    """10. Nicole (Aunt): Warm wooden pan-flute (C5-A5, < 3600 Hz).
    Active: Bars 6-7 (solo answer!), 8-11 (sweet 3rd chorus harmony!).
    Silent rest: Bars 0-5, 12-15 (10 quiet bars!)."""
    active_bars = {6, 7, 8, 9, 10, 11}
    buf = empty_stereo()
    notes = [
        # Bars 6-7: soaring warm wooden flute solo phrase!
        (6, 0, 77, 3.0), (6, 4, 76, 2.0), (6, 6, 77, 2.0), (6, 8, 81, 3.5), (6, 12, 79, 3.0),
        (7, 0, 79, 3.0), (7, 4, 74, 2.0), (7, 6, 76, 2.0), (7, 8, 79, 3.5), (7, 12, 74, 3.0),
        # Bars 8-11: sweet 3rd harmony floating with Nico's chorus (C5-A5!)
        (8, 0, 76, 3.0), (8, 5, 72, 2.5), (8, 8, 76, 3.0), (8, 12, 79, 3.0),
        (9, 0, 79, 3.0), (9, 5, 74, 2.5), (9, 8, 74, 3.0), (9, 12, 76, 3.0),
        (10, 0, 76, 3.0), (10, 4, 74, 2.5), (10, 8, 76, 3.5), (10, 12, 72, 3.0),
        (11, 0, 72, 3.0), (11, 5, 71, 2.5), (11, 8, 72, 3.0), (11, 12, 71, 3.0),
    ]
    for bar, step, midi, dur_st in notes:
        add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_pan_flute(midi_to_hz(midi), s16_dur(dur_st) + 0.10, 0.82, seed=bar * 41 + step), 0.24))
    buf = fft_bandpass(buf, low_hz=360.0, high_hz=3600.0, order=2)
    buf = fft_comfort_eq(buf, dip_db=-3.5, center_hz=3200.0, lp_hz=3600.0)
    buf = apply_circular_reverb(buf, ir_lush, wet=0.20)
    return apply_bar_rest_mask(buf, active_bars)


def build_laura(ir_room: np.ndarray) -> np.ndarray:
    """11. Laura (Cousin): Crisp warm syncopated off-beat funk-pluck skank ('&' of beats 1,2,3,4!).
    Active: Bars 4-7, 8-11 (chorus), 14-15 (turnaround).
    Silent rest: Bars 0-3, 12-13 (6 quiet bars!)."""
    active_bars = {4, 5, 6, 7, 8, 9, 10, 11, 14, 15}
    buf = empty_stereo()
    for bar in sorted(active_bars):
        # Unmistakable upbeat skank on '&' of 1,2,3,4 (steps 2, 6, 10, 14) + chorus bounce
        pattern = [2, 6, 10, 14]
        for i, st in enumerate(pattern):
            c = chord_at(bar, st / 4.0)
            vel = 0.86 if bar in (8, 9, 10, 11) else 0.72
            pan = -0.22 if i % 2 == 0 else 0.22
            for j, m in enumerate(c[:3]):
                add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_funk_pluck(midi_to_hz(m), 0.20, vel * (0.58 if j > 0 else 0.72)), pan))
    buf = fft_bandpass(buf, low_hz=260.0, high_hz=4200.0, order=2)
    buf = fft_comfort_eq(buf, dip_db=-3.5, center_hz=3400.0, lp_hz=4200.0)
    buf = apply_circular_reverb(buf, ir_room, wet=0.14)
    return apply_bar_rest_mask(buf, active_bars)


def build_helena(ir_lush: np.ndarray) -> np.ndarray:
    """12. Helena (Little Cousin): Sweet warm music-box / celesta (C5-D6, PURE 1x/2x/3x harmonics!).
    Active: Bars 4-5 (answering Nico), 8-11 (gentle offbeat chorus), 12-13 (breakdown!).
    Silent rest: Bars 0-3, 6-7, 14-15 (8 quiet bars!)."""
    active_bars = {4, 5, 8, 9, 10, 11, 12, 13}
    buf = empty_stereo()
    # Bars 4-5: sweet music-box answer motif in C5-D6 (72-86)
    motif = [
        (4, 2, 79, 2.0), (4, 6, 84, 2.0), (4, 10, 83, 2.0), (4, 14, 79, 2.0),
        (5, 2, 76, 2.0), (5, 6, 79, 2.0), (5, 10, 83, 2.5), (5, 14, 79, 2.0),
        # Bars 12-13: twinkling breakdown spotlight
        (12, 0, 77, 2.0), (12, 4, 81, 2.0), (12, 8, 84, 2.5), (12, 12, 81, 2.0),
        (13, 0, 79, 2.0), (13, 4, 83, 2.0), (13, 8, 79, 2.5), (13, 12, 76, 2.0),
    ]
    for bar, step, midi, dur_st in motif:
        add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_music_box(midi_to_hz(midi), s16_dur(dur_st) + 0.30, 0.80), 0.28))

    # Gentle offbeat twinkles in Chorus Bars 8-11 (C5-D6 max = 86)
    for bar in (8, 9, 10, 11):
        c = chord_at(bar, 0.0)
        for idx, st in enumerate((2, 6, 10, 14)):
            m = c[idx % len(c)] + 12
            while m < 72:
                m += 12
            while m > 86:
                m -= 12
            add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_music_box(midi_to_hz(m), 0.50, 0.68), 0.30 - (idx % 2) * 0.20))

    buf = fft_bandpass(buf, low_hz=420.0, high_hz=4200.0, order=2)
    buf = fft_comfort_eq(buf, dip_db=-3.5, center_hz=3500.0, lp_hz=4200.0)
    buf = apply_circular_reverb(buf, ir_lush, wet=0.22)
    return apply_bar_rest_mask(buf, active_bars)


def build_tita(ir_lush: np.ndarray) -> np.ndarray:
    """13. Tita (Great-Aunt): Soft brushed shaker (< 5200 Hz) + warm low 'ooh' choir pad (< 2200 Hz).
    Active: Bars 4-15. Silent rest: Bars 0-3 (4 quiet bars!)."""
    active_bars = {4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15}
    buf = empty_stereo()
    swing_shift = int(SAMPLES_PER_16TH * 0.12)
    for bar in sorted(active_bars):
        chord = chord_at(bar, 0.0)
        pad_dur = s16_dur(16) + 0.22
        for i, m in enumerate(chord):
            pan = -0.32 + (i / max(1, len(chord) - 1)) * 0.64
            midi = m
            while midi > 64:
                midi -= 12
            while midi < 50:
                midi += 12
            vel = 0.72 if bar in (8, 9, 10, 11, 12, 13) else 0.54
            add_stereo_wrapped(buf, s16(bar, 0), to_stereo(synth_choir_pad(midi_to_hz(midi), pad_dur, vel), pan))

        if bar not in (12, 13):
            for st in (0, 2, 4, 6, 8, 10, 12, 14):
                accent = st in (0, 4, 8, 12)
                off = swing_shift if st % 4 == 2 else 0
                add_stereo_wrapped(buf, s16(bar, st) + off, to_stereo(synth_soft_shaker(0.42 if accent else 0.26, accent, seed=bar * 43 + st), -0.30 if st % 4 == 0 else 0.30))

    buf = fft_bandpass(buf, low_hz=150.0, high_hz=5200.0, order=2)
    buf = fft_comfort_eq(buf, dip_db=-3.5, center_hz=3500.0, lp_hz=5200.0)
    buf = apply_circular_reverb(buf, ir_lush, wet=0.22)
    return apply_bar_rest_mask(buf, active_bars)


# ---------- Gentle, Warm SFX Builders ----------

def sfx_coin() -> np.ndarray:
    d = int(0.46 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_music_box(midi_to_hz(79), 0.30, 0.80), -0.1))
    add_stereo_wrapped(buf, int(0.065 * SR), to_stereo(synth_music_box(midi_to_hz(84), 0.36, 0.90), 0.1))
    return fft_comfort_eq(buf, dip_db=-3.0, center_hz=3400.0, lp_hz=5000.0)


def sfx_bake() -> np.ndarray:
    d = int(0.60 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_paw_tap(200, 0.72, seed=3), 0.0))
    for i, m in enumerate([67, 72, 76, 79]):
        add_stereo_wrapped(buf, int((0.05 + i * 0.065) * SR), to_stereo(synth_marimba(midi_to_hz(m), 0.32, 0.74), -0.15 + i * 0.1))
    return fft_comfort_eq(buf, dip_db=-3.0, center_hz=3400.0, lp_hz=5000.0)


def sfx_feed() -> np.ndarray:
    d = int(0.54 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_marimba(midi_to_hz(64), 0.14, 0.74), -0.1))
    add_stereo_wrapped(buf, int(0.11 * SR), to_stereo(synth_marimba(midi_to_hz(69), 0.15, 0.78), 0.1))
    add_stereo_wrapped(buf, int(0.22 * SR), to_stereo(synth_kalimba(midi_to_hz(76), 0.30, 0.82), -0.08))
    add_stereo_wrapped(buf, int(0.29 * SR), to_stereo(synth_kalimba(midi_to_hz(79), 0.25, 0.86), 0.08))
    return fft_comfort_eq(buf, dip_db=-3.0, center_hz=3400.0, lp_hz=4800.0)


def sfx_hatch() -> np.ndarray:
    d = int(1.02 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_woodblock(980, 0.65), -0.15))
    add_stereo_wrapped(buf, int(0.11 * SR), to_stereo(synth_woodblock(1180, 0.72), 0.15))
    add_stereo_wrapped(buf, int(0.22 * SR), to_stereo(synth_paw_tap(250, 0.88, seed=8), 0.0))
    for i, m in enumerate([60, 64, 67, 71, 74, 79]):
        off = int((0.26 + i * 0.072) * SR)
        add_stereo_wrapped(buf, off, to_stereo(synth_kalimba(midi_to_hz(m), 0.60, 0.74), -0.28 + i * 0.11))
        add_stereo_wrapped(buf, off, to_stereo(synth_harp(midi_to_hz(m - 12), 0.60, 0.50), 0.18 - i * 0.06))
    return fft_comfort_eq(buf, dip_db=-3.0, center_hz=3400.0, lp_hz=4800.0)


def sfx_place() -> np.ndarray:
    d = int(0.36 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_paw_tap(160, 0.84, seed=14), 0.0))
    add_stereo_wrapped(buf, int(0.03 * SR), to_stereo(synth_marimba(midi_to_hz(67), 0.24, 0.80), -0.1))
    add_stereo_wrapped(buf, int(0.09 * SR), to_stereo(synth_marimba(midi_to_hz(72), 0.24, 0.72), 0.1))
    return fft_comfort_eq(buf, dip_db=-3.0, center_hz=3400.0, lp_hz=4600.0)


def sfx_clear() -> np.ndarray:
    d = int(0.52 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_soft_shaker(0.75, accent=True, seed=44), -0.2))
    add_stereo_wrapped(buf, int(0.05 * SR), to_stereo(synth_paw_tap(220, 0.75, seed=45), 0.0))
    for i, m in enumerate([72, 76, 79]):
        add_stereo_wrapped(buf, int((0.10 + i * 0.07) * SR), to_stereo(synth_music_box(midi_to_hz(m), 0.34, 0.70), 0.2 - i * 0.2))
    return fft_comfort_eq(buf, dip_db=-3.0, center_hz=3400.0, lp_hz=4800.0)


def sfx_party() -> np.ndarray:
    d = int(0.90 * SR)
    buf = empty_stereo(d)
    for i, m in enumerate([67, 72, 76, 79, 84]):
        add_stereo_wrapped(buf, int(i * 0.055 * SR), to_stereo(synth_funk_pluck(midi_to_hz(m), 0.32, 0.72), -0.25 + i * 0.12))
    for m in [55, 60, 64, 67]:
        add_stereo_wrapped(buf, int(0.26 * SR), to_stereo(synth_baritone_brass(midi_to_hz(m), 0.48, 0.44), 0.0))
    add_stereo_wrapped(buf, int(0.26 * SR), to_stereo(synth_soft_shaker(0.75, accent=True, seed=77), 0.2))
    return fft_comfort_eq(buf, dip_db=-3.0, center_hz=3400.0, lp_hz=4800.0)


def sfx_tap() -> np.ndarray:
    d = int(0.16 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_marimba(midi_to_hz(72), 0.14, 0.68), 0.0))
    return fft_comfort_eq(buf, dip_db=-3.0, center_hz=3400.0, lp_hz=4600.0)


def sfx_levelup() -> np.ndarray:
    d = int(1.04 * SR)
    buf = empty_stereo(d)
    for i, m in enumerate([60, 64, 67, 72, 76, 79]):
        off = int(i * 0.075 * SR)
        add_stereo_wrapped(buf, off, to_stereo(synth_baritone_brass(midi_to_hz(m - 12 if m >= 72 else m), 0.38, 0.48), -0.2 + i * 0.08))
        add_stereo_wrapped(buf, off, to_stereo(synth_music_box(midi_to_hz(m), 0.50, 0.66), 0.2 - i * 0.08))
    return fft_comfort_eq(buf, dip_db=-3.0, center_hz=3400.0, lp_hz=4800.0)


# ---------- Analysis, Envelopes & I/O ----------

def peak_and_rms_db(buf: np.ndarray) -> tuple[float, float]:
    pk = float(np.max(np.abs(buf)))
    rms = float(np.sqrt(np.mean(buf ** 2)))
    return lin_to_db(pk), lin_to_db(rms)


def normalize_to_peak_and_rms(buf: np.ndarray, target_rms_db: float, max_peak_db: float = -5.5) -> np.ndarray:
    pk, rms = peak_and_rms_db(buf)
    if pk < 1e-9 or rms < -90:
        return buf
    gain_db = target_rms_db - rms
    if pk + gain_db > max_peak_db:
        gain_db = max_peak_db - pk
    return buf * db_to_lin(gain_db)


def compute_stem_envelope(mastered_buf: np.ndarray, pre_scale_buf: np.ndarray) -> dict:
    """
    Compute exact 256-step envelope, quietBars count, and debounced onset indices.
    quietBars is verified on the MASTERED audio (< -45 dBFS RMS), while step
    expression/onsets use the pre-headroom-scale stem so every real note attack
    drives lively, musical dancing across [0.0 .. 1.0]!
    """
    steps: list[float] = []
    quiet_bars = 0
    for bar in range(LOOP_BARS):
        seg = mastered_buf[bar * SAMPLES_PER_BAR:(bar + 1) * SAMPLES_PER_BAR]
        _, bar_rms_db = peak_and_rms_db(seg)
        if bar_rms_db < -45.0:
            quiet_bars += 1

    # Measure active-step dynamic reference so legato flutes/kalimbas breathe musically
    raw_dbs: list[float] = []
    for idx in range(TOTAL_STEPS):
        seg = pre_scale_buf[idx * SAMPLES_PER_16TH:(idx + 1) * SAMPLES_PER_16TH]
        _, step_rms_db = peak_and_rms_db(seg)
        raw_dbs.append(step_rms_db)

    active_dbs = [d for d in raw_dbs if d >= -43.0]
    hi_db = float(np.percentile(active_dbs, 95)) if active_dbs else -16.0
    lo_db = max(-44.0, hi_db - 22.0)

    for idx in range(TOTAL_STEPS):
        d = raw_dbs[idx]
        if d < -43.0:
            val = 0.0
        else:
            val = max(0.0, min(1.0, (d - lo_db) / max(6.0, hi_db - lo_db)))
        steps.append(round(val, 3))

    onsets: list[int] = []
    last_onset = -999
    for idx in range(TOTAL_STEPS):
        prev = steps[(idx - 1) % TOTAL_STEPS]
        cur = steps[idx]
        if cur >= 0.22 and (cur - prev >= 0.11 or (prev < 0.08 and cur >= 0.22)):
            if idx - last_onset >= 2:
                onsets.append(idx)
                last_onset = idx

    return {"quietBars": quiet_bars, "steps": steps, "onsets": onsets}


def write_wav_16bit(path: Path, buf: np.ndarray) -> None:
    clipped = np.clip(buf, -0.9999, 0.9999)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def encode_m4a(wav_path: Path, out_m4a: Path, bitrate: int = 112000) -> None:
    subprocess.run(
        [
            "/usr/bin/afconvert",
            "-f", "m4af",
            "-d", "aac",
            "-b", str(bitrate),
            "-q", "127",
            str(wav_path),
            str(out_m4a),
        ],
        check=True,
    )


def main() -> None:
    OUT_STEMS.mkdir(parents=True, exist_ok=True)
    OUT_SFX.mkdir(parents=True, exist_ok=True)
    OUT_ENVELOPES.parent.mkdir(parents=True, exist_ok=True)

    print(f"Round 4 generating My Singing Nico audio @ {BPM} BPM, {LOOP_BARS} bars = {DURATION:.6f}s ({N:,} samples + 0.25s wrap tail)")
    ir_room = make_reverb_ir(decay_s=0.90, predelay_s=0.014, damp_hz=3600.0, seed=101)
    ir_lush = make_reverb_ir(decay_s=1.20, predelay_s=0.018, damp_hz=3400.0, seed=202)

    stem_specs = [
        ("nicolas",  lambda: build_nicolas(ir_room),  -18.0),
        ("cassiano", build_cassiano,                  -19.2),
        ("frida",    lambda: build_frida(ir_room),    -18.8),
        ("isabella", lambda: build_isabella(ir_lush), -20.5),
        ("hermes",   lambda: build_hermes(ir_room),   -20.0),
        ("lia",      lambda: build_lia(ir_room),      -20.0),
        ("anselmo",  lambda: build_anselmo(ir_room),  -20.5),
        ("erica",    lambda: build_erica(ir_lush),    -21.0),
        ("henrique", lambda: build_henrique(ir_room), -18.8),
        ("nicole",   lambda: build_nicole(ir_lush),   -20.2),
        ("laura",    lambda: build_laura(ir_room),    -20.6),
        ("helena",   lambda: build_helena(ir_lush),   -20.5),
        ("tita",     lambda: build_tita(ir_lush),     -19.8),
    ]

    stems: dict[str, np.ndarray] = {}
    pre_scale_stems: dict[str, np.ndarray] = {}
    for sid, fn, target_rms_db in stem_specs:
        raw = fn()
        assert raw.shape == (N, 2), f"{sid} wrong shape: {raw.shape}"
        pk_r, rms_r = peak_and_rms_db(raw)
        if pk_r - rms_r > 13.0:
            cap = db_to_lin(rms_r + 13.0)
            raw = soft_sat(raw / max(1e-9, cap), 1.10) * cap
        normed = normalize_to_peak_and_rms(raw, target_rms_db=target_rms_db, max_peak_db=-5.6)
        pre_scale_stems[sid] = normed.copy()
        stems[sid] = normed

    # Full 13-stem linear sum headroom check: strictly <= -3.2 dBFS!
    full_mix = empty_stereo()
    for s in stems.values():
        full_mix += s

    mix_pk_db, mix_rms_db = peak_and_rms_db(full_mix)
    TARGET_MIX_PEAK_DB = -3.25
    if mix_pk_db > TARGET_MIX_PEAK_DB:
        scale_db = TARGET_MIX_PEAK_DB - mix_pk_db
        scale_lin = db_to_lin(scale_db)
        print(f"Scaling all 13 stems uniformly by {scale_db:+.2f} dB so summed mix peaks at {TARGET_MIX_PEAK_DB:.2f} dBFS")
        for sid in stems:
            stems[sid] *= scale_lin
        full_mix *= scale_lin
        mix_pk_db, mix_rms_db = peak_and_rms_db(full_mix)

    clipped_samples = int(np.sum(np.abs(full_mix) >= 0.9999))
    assert clipped_samples == 0, f"Detected {clipped_samples} clipped samples!"
    assert mix_pk_db <= -3.2, f"Summed mix too hot: {mix_pk_db:.2f} dBFS"

    # Compute envelopes over the mastered stems (boost gently? Compute from normalized-solo reference so quiet rest bars stay 0!)
    envelopes_out: dict[str, dict] = {}
    total_bytes = 0

    print("\n=== ROUND 4 STEM REPORT ===")
    print(f"{'Stem':<10} {'Loop(s)':>8} {'File(s)':>8} {'Peak(dB)':>9} {'RMS(dB)':>9} {'Quiet':>7} {'Onsets':>7} {'Size(KB)':>9}")
    print("-" * 78)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for sid, _, _ in stem_specs:
            buf = stems[sid]
            pk_db, rms_db = peak_and_rms_db(buf)
            assert pk_db <= -5.5, f"{sid} peak {pk_db:.2f} > -5.5 dBFS"

            # Envelope: quietBars on mastered audio, expressive dynamics/onsets on pre-scale solo stem
            env_info = compute_stem_envelope(buf, pre_scale_stems[sid])
            if sid not in ("cassiano", "henrique"):
                assert env_info["quietBars"] >= 4, f"{sid} only has {env_info['quietBars']} quiet bars!"
            envelopes_out[sid] = {
                "danceStyle": DANCE_STYLES[sid],
                "quietBars": env_info["quietBars"],
                "steps": env_info["steps"],
                "onsets": env_info["onsets"],
            }

            # Append +0.25 s circular continuation of Bar 1 for seamless AAC looping!
            buf_with_tail = np.concatenate([buf, buf[:WRAP_TAIL_SAMPLES]], axis=0)
            wav_p = tmp_dir / f"{sid}.wav"
            out_p = OUT_STEMS / f"{sid}.m4a"
            write_wav_16bit(wav_p, buf_with_tail)
            encode_m4a(wav_p, out_p, bitrate=112000)
            sz = out_p.stat().st_size
            total_bytes += sz
            print(
                f"{sid:<10} {buf.shape[0]/SR:>8.3f} {buf_with_tail.shape[0]/SR:>8.3f} "
                f"{pk_db:>9.2f} {rms_db:>9.2f} {env_info['quietBars']:>4}/16 {len(env_info['onsets']):>7} {sz/1024:>9.1f}"
            )

        print("-" * 78)
        print(f"{'SUM MIX':<10} {DURATION:>8.3f} {'-':>8} {mix_pk_db:>9.2f} {mix_rms_db:>9.2f} {'0 clip':>7} {'-':>7} {'(virtual)':>9}")

        sfx_specs = [
            ("coin",    sfx_coin,    -5.0),
            ("bake",    sfx_bake,    -5.0),
            ("feed",    sfx_feed,    -5.0),
            ("hatch",   sfx_hatch,   -4.5),
            ("place",   sfx_place,   -5.0),
            ("clear",   sfx_clear,   -5.0),
            ("party",   sfx_party,   -4.5),
            ("tap",     sfx_tap,     -6.0),
            ("levelup", sfx_levelup, -4.5),
        ]
        print("\n=== ROUND 4 SFX REPORT ===")
        print(f"{'SFX':<10} {'Dur(s)':>8} {'Peak(dB)':>9} {'RMS(dB)':>9} {'Size(KB)':>9}")
        print("-" * 50)
        for sname, fn, target_pk in sfx_specs:
            raw = fn()
            pk, _ = peak_and_rms_db(raw)
            buf = raw * db_to_lin(target_pk - pk) if pk > -90 else raw
            pk_db, rms_db = peak_and_rms_db(buf)
            wav_p = tmp_dir / f"{sname}.wav"
            out_p = OUT_SFX / f"{sname}.m4a"
            write_wav_16bit(wav_p, buf)
            encode_m4a(wav_p, out_p, bitrate=112000)
            sz = out_p.stat().st_size
            total_bytes += sz
            print(f"{sname:<10} {buf.shape[0]/SR:>8.3f} {pk_db:>9.2f} {rms_db:>9.2f} {sz/1024:>9.1f}")

    # Write src/config/stemEnvelopes.json
    envelope_doc = {
        "bpm": BPM,
        "loopBars": LOOP_BARS,
        "stepsPerBar": STEPS_PER_BAR,
        "totalSteps": TOTAL_STEPS,
        "creatures": envelopes_out,
    }
    OUT_ENVELOPES.write_text(json.dumps(envelope_doc, separators=(",", ":")))

    print("-" * 50)
    print(f"TOTAL AUDIO SIZE: {total_bytes / (1024 * 1024):.2f} MB ({total_bytes:,} bytes)")
    print(f"WROTE ENVELOPES:  {OUT_ENVELOPES} ({OUT_ENVELOPES.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
