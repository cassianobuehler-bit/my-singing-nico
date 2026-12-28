#!/usr/bin/env python3
"""
Generate original 16-bar joyful tropical family-pop multi-stem song and SFX
for My Singing Nico.

Specs:
- 108 BPM, 4/4, 16 bars = 64 beats = 35.555556 s exact
- 44100 Hz stereo -> EXACT integer sample count: 1,568,000 samples
  (1 beat = 24,500 samples, 1 16th = 6,125 samples, 1 bar = 98,000 samples!)
- Seamless circular DSP (FFT reverb & delay wrap cleanly across bar 16 -> bar 1)
- Encoded to AAC .m4a via macOS /usr/bin/afconvert
- Verifies individual peaks <= -3.0 dBFS and summed 13-stem mix < -1.0 dBFS
"""

from __future__ import annotations

import math
import os
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 44100
BPM = 108
BEATS_PER_BAR = 4
LOOP_BARS = 16
TOTAL_BEATS = BEATS_PER_BAR * LOOP_BARS  # 64
SAMPLES_PER_16TH = SR * 60 // (BPM * 4)  # 6125 exact!
SAMPLES_PER_BEAT = SAMPLES_PER_16TH * 4  # 24500 exact!
SAMPLES_PER_BAR = SAMPLES_PER_BEAT * 4   # 98000 exact!
N = SAMPLES_PER_BAR * LOOP_BARS          # 1,568,000 exact!
DURATION = N / SR                        # 35.5555555556 s exact

ROOT = Path(__file__).resolve().parent.parent
OUT_STEMS = ROOT / "public" / "assets" / "audio" / "stems"
OUT_SFX = ROOT / "public" / "assets" / "audio" / "sfx"

# Note name -> Hz helper
NOTE_SEMITONES = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
    "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
}


def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def note_to_midi(name: str) -> int:
    # e.g., "C4", "F#5", "Bb3"
    if len(name) >= 2 and name[1] in ("#", "b"):
        pc, oct_s = name[:2], name[2:]
    else:
        pc, oct_s = name[:1], name[1:]
    return (int(oct_s) + 1) * 12 + NOTE_SEMITONES[pc]


def hz(name: str) -> float:
    return midi_to_hz(note_to_midi(name))


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def lin_to_db(lin: float) -> float:
    if lin <= 1e-12:
        return -120.0
    return 20.0 * math.log10(lin)


def empty_stereo(length: int = N) -> np.ndarray:
    return np.zeros((length, 2), dtype=np.float64)


def add_stereo_wrapped(buf: np.ndarray, start_sample: int, clip: np.ndarray) -> None:
    """Add clip (len, 2) into circular buffer buf (L, 2) wrapping seamlessly."""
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
        if rem <= L:
            buf[:rem] += clip[first:]
        else:
            # Extremely long tail wrapping multiple times
            pos = 0
            while pos < rem:
                chunk = min(L, rem - pos)
                buf[:chunk] += clip[first + pos:first + pos + chunk]
                pos += chunk


def pan_gains(pan: float) -> tuple[float, float]:
    """Equal-power pan in [-1, 1]."""
    p = max(-1.0, min(1.0, pan))
    angle = (p + 1.0) * (math.pi * 0.25)
    return math.cos(angle), math.sin(angle)


def to_stereo(mono: np.ndarray, pan: float = 0.0) -> np.ndarray:
    l_g, r_g = pan_gains(pan)
    out = np.empty((mono.shape[0], 2), dtype=np.float64)
    out[:, 0] = mono * l_g
    out[:, 1] = mono * r_g
    return out


# ---------- Frequency-domain filters (zero-phase, circular) ----------

def fft_bandpass(buf: np.ndarray, low_hz: float | None = None, high_hz: float | None = None, order: int = 2) -> np.ndarray:
    """Smooth circular Butterworth-like magnitude filter via rFFT."""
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


def fft_shelf_tilt(buf: np.ndarray, pivot_hz: float = 1000.0, high_db: float = 0.0) -> np.ndarray:
    """Gentle tonal tilt / air boost."""
    if abs(high_db) < 0.05:
        return buf
    L = buf.shape[0]
    freqs = np.fft.rfftfreq(L, d=1.0 / SR)
    # smooth transition across 1.5 octaves around pivot
    x = np.log2(np.maximum(freqs, 10.0) / pivot_hz)
    t = 0.5 * (1.0 + np.tanh(x * 1.1))
    gain = np.power(10.0, (high_db * t) / 20.0)
    if buf.ndim == 1:
        return np.fft.irfft(np.fft.rfft(buf) * gain, n=L)
    out = np.empty_like(buf)
    for ch in range(buf.shape[1]):
        out[:, ch] = np.fft.irfft(np.fft.rfft(buf[:, ch]) * gain, n=L)
    return out


def make_reverb_ir(decay_s: float = 1.4, predelay_s: float = 0.018, damp_hz: float = 4800.0, seed: int = 101) -> np.ndarray:
    rng = np.random.default_rng(seed)
    ir_len = min(N, int((decay_s * 1.4 + predelay_s) * SR))
    ir = np.zeros((ir_len, 2), dtype=np.float64)
    pd = int(predelay_s * SR)
    t = np.arange(ir_len - pd, dtype=np.float64) / SR
    env = np.exp(-t * (6.2 / decay_s)) * (1.0 - np.exp(-t * 140.0))
    for ch in range(2):
        noise = rng.standard_normal(ir_len - pd)
        ir[pd:, ch] = noise * env
    # Subtle early reflections for lushness
    early_ms = [(11, 0.35, 0), (17, 0.28, 1), (24, 0.24, 0), (31, 0.22, 1), (42, 0.16, 0), (51, 0.15, 1)]
    for ms, amp, ch in early_ms:
        idx = int(ms * 0.001 * SR)
        if idx < ir_len:
            ir[idx, ch] += amp
    ir = fft_bandpass(ir, low_hz=180.0, high_hz=damp_hz, order=2)
    # Normalize IR energy cleanly
    rms = np.sqrt(np.mean(ir ** 2))
    if rms > 1e-12:
        ir /= (rms * 18.0)
    return ir


def apply_circular_reverb(buf: np.ndarray, ir: np.ndarray, wet: float = 0.2) -> np.ndarray:
    if wet <= 0.0:
        return buf
    L = buf.shape[0]
    padded = np.zeros((L, 2), dtype=np.float64)
    ir_len = min(L, ir.shape[0])
    padded[:ir_len] = ir[:ir_len]
    rev = np.empty_like(buf)
    for ch in range(2):
        rev[:, ch] = np.fft.irfft(np.fft.rfft(buf[:, ch]) * np.fft.rfft(padded[:, ch]), n=L)
    return buf * (1.0 - wet * 0.25) + rev * wet


def apply_circular_delay(buf: np.ndarray, delay_samples: int, feedback: float = 0.32, wet: float = 0.22, lp_hz: float = 3800.0, ping_pong: bool = True) -> np.ndarray:
    if wet <= 0.0:
        return buf
    d = delay_samples % buf.shape[0]
    fb_sig = np.zeros_like(buf)
    cur = buf.copy()
    gain = 1.0
    for _ in range(5):
        gain *= feedback
        if gain < 0.02:
            break
        cur = np.roll(cur, d, axis=0)
        if ping_pong:
            cur = cur[:, ::-1]
        cur = fft_bandpass(cur, low_hz=200.0, high_hz=lp_hz, order=1)
        fb_sig += cur * gain
    return buf + fb_sig * wet


def soft_sat(x: np.ndarray, drive: float = 1.3) -> np.ndarray:
    return np.tanh(x * drive) / math.tanh(drive)


# ---------- Envelopes ----------

def adsr(length: int, attack_s: float, decay_s: float, sustain: float, release_s: float) -> np.ndarray:
    t = np.arange(length, dtype=np.float64) / SR
    dur = length / SR
    a = max(0.0005, attack_s)
    r = max(0.001, release_s)
    d = max(0.001, decay_s)
    env = np.empty(length, dtype=np.float64)
    rel_start = max(a, dur - r)
    # Attack
    m_a = t < a
    env[m_a] = 0.5 * (1.0 - np.cos(math.pi * t[m_a] / a))
    # Decay -> sustain
    m_ds = (t >= a) & (t < rel_start)
    dt = t[m_ds] - a
    env[m_ds] = sustain + (1.0 - sustain) * np.exp(-dt * (4.0 / d))
    # Release
    m_r = t >= rel_start
    if np.any(m_r):
        s_val = sustain + (1.0 - sustain) * math.exp(-max(0.0, rel_start - a) * (4.0 / d))
        rt = (t[m_r] - rel_start) / max(1e-6, dur - rel_start)
        env[m_r] = s_val * (0.5 * (1.0 + np.cos(math.pi * np.clip(rt, 0.0, 1.0))))
    return env


def perc_env(length: int, attack_s: float, decay_s: float) -> np.ndarray:
    t = np.arange(length, dtype=np.float64) / SR
    a = max(0.0004, attack_s)
    env = (1.0 - np.exp(-t / (a * 0.35))) * np.exp(-t / max(0.002, decay_s))
    # Smooth last 3ms so zero clicks
    fade = min(length // 4, int(0.004 * SR))
    if fade > 0:
        env[-fade:] *= np.linspace(1.0, 0.0, fade)
    return env


# ---------- Instrument Synthesizers ----------

def synth_marimba(freq: float, dur_s: float, vel: float = 0.9) -> np.ndarray:
    """Warm wooden rosewood marimba with resonant 4x overtone & soft mallet click."""
    length = max(64, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    # Fundamental + signature marimba 4th & 10th partials (4.0 and 9.2 approx)
    body = (
        np.sin(2 * math.pi * freq * t) * np.exp(-t / (0.28 + 0.08 * (440 / max(freq, 120))))
        + 0.34 * np.sin(2 * math.pi * freq * 3.98 * t) * np.exp(-t / 0.055)
        + 0.09 * np.sin(2 * math.pi * freq * 2.0 * t) * np.exp(-t / 0.14)
        + 0.06 * np.sin(2 * math.pi * freq * 9.2 * t) * np.exp(-t / 0.018)
    )
    # Soft mallet transient
    rng = np.random.default_rng(int(freq * 13) % 9999)
    click = rng.standard_normal(min(length, int(0.012 * SR))) * np.exp(-np.arange(min(length, int(0.012 * SR))) / (0.0022 * SR))
    sig = body * (1.0 - np.exp(-t / 0.0018))
    sig[:click.shape[0]] += click * 0.14
    fade = min(length // 4, int(0.015 * SR))
    sig[-fade:] *= np.linspace(1.0, 0.0, fade)
    return sig * vel * 0.65


def synth_vocal_lead(freq: float, dur_s: float, vel: float = 0.85, vowel: str = "a") -> np.ndarray:
    """Joyful warm cartoon vocal-synth formant ('la / ah / ooh') with gentle vibrato & scoop."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    # Pitch scoop + gentle delayed vibrato
    scoop = 1.0 - 0.045 * np.exp(-t / 0.028)
    vib_depth = 0.008 * np.clip((t - 0.09) / 0.18, 0.0, 1.0)
    inst_freq = freq * scoop * (1.0 + vib_depth * np.sin(2 * math.pi * 5.6 * t))
    phase = 2 * math.pi * np.cumsum(inst_freq) / SR

    # Formant bands for cheerful kid/pop vowels
    formants = {
        "a": [(800, 1.0, 90), (1350, 0.65, 110), (2600, 0.30, 160)],
        "e": [(520, 0.9, 80), (1950, 0.72, 130), (2750, 0.32, 160)],
        "o": [(450, 1.0, 75), (850, 0.68, 95), (2450, 0.18, 140)],
        "u": [(360, 1.0, 70), (700, 0.45, 90), (2200, 0.12, 140)],
    }[vowel]

    sig = np.zeros(length, dtype=np.float64)
    max_h = min(22, int(SR * 0.4 / max(freq, 80.0)))
    for h in range(1, max_h + 1):
        hf = freq * h
        gain = 1.0 / (h ** 0.85)
        f_resp = 0.0
        for cf, amp, bw in formants:
            f_resp += amp * math.exp(-((hf - cf) / (bw * 2.2)) ** 2)
        sig += (gain * (0.22 + 0.95 * f_resp)) * np.sin(h * phase)

    env = adsr(length, 0.022, 0.09, 0.78, min(0.08, dur_s * 0.32))
    return soft_sat(sig * env * vel * 0.45, 1.15)


def synth_bass(freq: float, dur_s: float, vel: float = 0.9) -> np.ndarray:
    """Warm bouncy plucked tropical electric bass (tight sub + warm pluck harmonics)."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    # Tiny upward punch pitch envelope
    pf = freq * (1.0 + 0.018 * np.exp(-t / 0.014))
    phase = 2 * math.pi * np.cumsum(pf) / SR
    # Rich low harmonics decaying naturally like fingers on flatwound strings
    sig = (
        1.00 * np.sin(phase) * np.exp(-t / (dur_s * 1.15))
        + 0.46 * np.sin(2 * phase) * np.exp(-t / (dur_s * 0.65))
        + 0.22 * np.sin(3 * phase) * np.exp(-t / 0.16)
        + 0.10 * np.sin(4 * phase) * np.exp(-t / 0.075)
        + 0.05 * np.sin(5 * phase) * np.exp(-t / 0.04)
    )
    env = adsr(length, 0.005, 0.14, 0.62, min(0.045, dur_s * 0.25))
    out = soft_sat(sig * env * vel * 0.72, 1.25)
    return out


def synth_frida_bark(freq: float, dur_s: float = 0.19, vel: float = 0.85, kind: str = "boof", seed: int = 7) -> np.ndarray:
    """
    Adorable rhythmic pitched puppy 'boof/woof/yap' formant percussion!
    Tuned harmonically to the song key so Frida literally sings along joyfully.
    """
    rng = np.random.default_rng(seed)
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR

    if kind == "yap":
        # Cute bright rising-then-falling puppy "yip-yap!"
        pitch_curve = freq * (0.94 + 0.36 * np.sin(math.pi * np.clip(t / (dur_s * 0.72), 0.0, 1.0)))
        f1, f2 = 620.0, 1450.0
        breath_amt = 0.20
    else:
        # Warm bouncy "boof / woof!"
        pitch_curve = freq * (0.86 + 0.28 * np.exp(-t / 0.055) - 0.18 * (t / dur_s))
        f1, f2 = 460.0, 1020.0
        breath_amt = 0.28

    phase = 2 * math.pi * np.cumsum(pitch_curve) / SR
    voice = np.zeros(length, dtype=np.float64)
    for h in range(1, 14):
        hf = freq * h
        r = (
            math.exp(-((hf - f1) / 220.0) ** 2)
            + 0.72 * math.exp(-((hf - f2) / 300.0) ** 2)
            + 0.28 * math.exp(-((hf - 2350.0) / 480.0) ** 2)
        )
        voice += (0.28 + r) * (1.0 / (h ** 0.75)) * np.sin(h * phase)

    # Cute fluffy breathy "wf!" burst
    noise = rng.standard_normal(length)
    breath = fft_bandpass(noise, low_hz=550.0, high_hz=2600.0, order=2)
    breath_env = np.exp(-((t - 0.018) / 0.028) ** 2) * 0.8 + np.exp(-t / 0.045) * 0.3
    env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / (dur_s * 0.36))
    fade = min(length // 4, int(0.018 * SR))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)

    sig = (voice * 0.55 + breath * breath_env * breath_amt) * env * vel * 0.82
    return soft_sat(sig, 1.15)


def synth_paw_tap(pitch: float = 190.0, vel: float = 0.65, seed: int = 11) -> np.ndarray:
    """Soft bouncy paw-tap thump."""
    rng = np.random.default_rng(seed)
    length = int(0.095 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    f = pitch * (1.0 + 1.1 * np.exp(-t / 0.012))
    body = np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t / 0.032)
    click = fft_bandpass(rng.standard_normal(length), low_hz=900, high_hz=3200, order=2) * np.exp(-t / 0.008)
    return (body * 0.75 + click * 0.25) * vel * 0.72


def synth_pant_shaker(vel: float = 0.35, bright: bool = False, seed: int = 21) -> np.ndarray:
    """Cute rhythmic fluffy panting hi-hat / shaker."""
    rng = np.random.default_rng(seed)
    length = int(0.075 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    n = rng.standard_normal(length)
    lo, hi = (2600, 9500) if bright else (1400, 6200)
    filt = fft_bandpass(n, low_hz=lo, high_hz=hi, order=2)
    env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / 0.024)
    return filt * env * vel * 0.55


def synth_celesta(freq: float, dur_s: float, vel: float = 0.8) -> np.ndarray:
    """Sparkling warm celesta / kalimba bell tone."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    sig = (
        1.00 * np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.42)
        + 0.32 * np.sin(2 * math.pi * freq * 2.0 * t) * np.exp(-t / 0.24)
        + 0.14 * np.sin(2 * math.pi * freq * 3.0 * t) * np.exp(-t / 0.14)
        + 0.08 * np.sin(2 * math.pi * freq * 4.02 * t) * np.exp(-t / 0.09)
        + 0.04 * np.sin(2 * math.pi * freq * 6.01 * t) * np.exp(-t / 0.04)
    )
    env = (1.0 - np.exp(-t / 0.0025))
    fade = min(length // 4, int(0.025 * SR))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)
    return sig * env * vel * 0.48


def synth_brass(freq: float, dur_s: float, vel: float = 0.78) -> np.ndarray:
    """Warm jolly muted flugelhorn / soft brass stab with blooming harmonic sweep."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    vib = 1.0 + 0.004 * np.clip((t - 0.12) / 0.2, 0.0, 1.0) * np.sin(2 * math.pi * 5.2 * t)
    scoop = 1.0 - 0.015 * np.exp(-t / 0.02)
    phase = 2 * math.pi * np.cumsum(freq * scoop * vib) / SR
    sig = np.zeros(length, dtype=np.float64)
    # Brightness blooms during attack like a warm horn puff
    bloom = 0.35 + 0.65 * (1.0 - np.exp(-t / 0.045)) * np.exp(-t / max(0.25, dur_s * 1.1))
    for h in range(1, 10):
        h_env = bloom ** (max(0.0, h - 2) * 0.55)
        amp = (1.0 / (h ** 1.08)) * h_env
        if h == 2:
            amp *= 1.15  # warm rounded second harmonic
        sig += amp * np.sin(h * phase)
    env = adsr(length, 0.028, 0.10, 0.72, min(0.09, dur_s * 0.35))
    return soft_sat(sig * env * vel * 0.50, 1.2)


def synth_rhodes(freq: float, dur_s: float, vel: float = 0.7) -> np.ndarray:
    """Lush warm Rhodes electric piano note with delicate tine bell attack."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    # Subtle warm FM tine sparkle on attack
    mod = 0.55 * np.exp(-t / 0.09) * np.sin(2 * math.pi * freq * 1.0 * t)
    body = np.sin(2 * math.pi * freq * t + mod * 0.55) * np.exp(-t / (dur_s * 1.45))
    tine = 0.24 * np.sin(2 * math.pi * freq * 3.0 * t) * np.exp(-t / 0.14)
    tine += 0.12 * np.sin(2 * math.pi * freq * 7.0 * t) * np.exp(-t / 0.032)
    env = adsr(length, 0.008, 0.20, 0.70, min(0.14, dur_s * 0.28))
    return (body + tine) * env * vel * 0.34


def synth_accordion(freq: float, dur_s: float, vel: float = 0.72) -> np.ndarray:
    """Playful breezy woodwind/musette accordion counter-voice."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    vib = 1.0 + 0.005 * np.clip((t - 0.1) / 0.15, 0.0, 1.0) * np.sin(2 * math.pi * 5.8 * t)
    p1 = 2 * math.pi * np.cumsum(freq * vib) / SR
    # Gentle musette detune for cheerful European/Brazilian charm
    p2 = 2 * math.pi * np.cumsum(freq * 1.0042 * vib) / SR
    sig = np.zeros(length, dtype=np.float64)
    for h, w in [(1, 1.0), (2, 0.42), (3, 0.34), (4, 0.14), (5, 0.10), (6, 0.05)]:
        sig += w * (0.58 * np.sin(h * p1) + 0.42 * np.sin(h * p2))
    env = adsr(length, 0.025, 0.08, 0.78, min(0.07, dur_s * 0.3))
    return soft_sat(sig * env * vel * 0.38, 1.1)


def synth_harp(freq: float, dur_s: float, vel: float = 0.72) -> np.ndarray:
    """Warm plucked pizzicato harp string."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    sig = (
        1.00 * np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.72)
        + 0.42 * np.sin(2 * math.pi * freq * 2.0 * t) * np.exp(-t / 0.40)
        + 0.18 * np.sin(2 * math.pi * freq * 3.0 * t) * np.exp(-t / 0.22)
        + 0.09 * np.sin(2 * math.pi * freq * 4.0 * t) * np.exp(-t / 0.11)
        + 0.04 * np.sin(2 * math.pi * freq * 5.0 * t) * np.exp(-t / 0.06)
    )
    env = (1.0 - np.exp(-t / 0.003))
    fade = min(length // 4, int(0.03 * SR))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)
    return sig * env * vel * 0.45


def synth_flute(freq: float, dur_s: float, vel: float = 0.78, seed: int = 33) -> np.ndarray:
    """Soaring sunny tropical flute/whistle with gentle breath noise & sweet vibrato."""
    rng = np.random.default_rng(seed)
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    scoop = 1.0 - 0.032 * np.exp(-t / 0.025)
    vib = 1.0 + 0.007 * np.clip((t - 0.08) / 0.18, 0.0, 1.0) * np.sin(2 * math.pi * 5.4 * t)
    phase = 2 * math.pi * np.cumsum(freq * scoop * vib) / SR
    tone = (
        np.sin(phase)
        + 0.18 * np.sin(2 * phase)
        + 0.05 * np.sin(3 * phase)
    )
    breath = fft_bandpass(rng.standard_normal(length), low_hz=max(700, freq * 1.4), high_hz=min(9000, freq * 4.5), order=2)
    breath_env = 0.14 * np.exp(-t / 0.065) + 0.045
    env = adsr(length, 0.030, 0.08, 0.84, min(0.09, dur_s * 0.30))
    return (tone * 0.85 + breath * breath_env) * env * vel * 0.45


def synth_pluck(freq: float, dur_s: float, vel: float = 0.75) -> np.ndarray:
    """Bright cheerful pop-pluck synth (warm filtered saw-triangle blend)."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    phase = 2 * math.pi * freq * t
    brightness = np.exp(-t / 0.085)
    sig = np.zeros(length, dtype=np.float64)
    for h in range(1, 10):
        sig += (1.0 / (h ** 1.05)) * (brightness ** (max(0, h - 1) * 0.55)) * np.sin(h * phase)
    env = perc_env(length, 0.003, max(0.08, dur_s * 0.58))
    return soft_sat(sig * env * vel * 0.46, 1.15)


def synth_glock(freq: float, dur_s: float, vel: float = 0.72) -> np.ndarray:
    """Twinkling pure high glockenspiel chime."""
    length = max(128, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    sig = (
        1.00 * np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.55)
        + 0.25 * np.sin(2 * math.pi * freq * 2.756 * t) * np.exp(-t / 0.16)
        + 0.10 * np.sin(2 * math.pi * freq * 5.404 * t) * np.exp(-t / 0.06)
    )
    env = 1.0 - np.exp(-t / 0.0012)
    fade = min(length // 4, int(0.02 * SR))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)
    return sig * env * vel * 0.34


def synth_choir_pad(freq: float, dur_s: float, vel: float = 0.6) -> np.ndarray:
    """Warm angelic vowel-choir pad ('ooh/aah') gently hugging the chords."""
    length = max(256, int(dur_s * SR))
    t = np.arange(length, dtype=np.float64) / SR
    sig = np.zeros(length, dtype=np.float64)
    for detune in (-0.0038, 0.0, 0.0041):
        vib = 1.0 + 0.003 * np.sin(2 * math.pi * (4.6 + detune * 200) * t)
        phase = 2 * math.pi * np.cumsum(freq * (1.0 + detune) * vib) / SR
        for h in range(1, 9):
            hf = freq * h
            # Warm airy 'ooh/ah' formant
            f_gain = (
                1.0 * math.exp(-((hf - 460) / 240) ** 2)
                + 0.65 * math.exp(-((hf - 1020) / 360) ** 2)
                + 0.18 * math.exp(-((hf - 2400) / 550) ** 2)
            )
            sig += (0.20 + f_gain) * (1.0 / (h ** 1.15)) * np.sin(h * phase)
    env = adsr(length, 0.28, 0.30, 0.85, 0.38)
    return sig * env * vel * 0.095


# ---------- Percussion Synthesizers ----------

def synth_soft_kick(vel: float = 0.85) -> np.ndarray:
    length = int(0.24 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    f = 54.0 + 96.0 * np.exp(-t / 0.022)
    body = np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t / 0.115)
    thump = np.sin(2 * math.pi * 185 * t) * np.exp(-t / 0.015) * 0.22
    env = 1.0 - np.exp(-t / 0.002)
    return soft_sat((body + thump) * env * vel * 0.85, 1.25)


def synth_conga(freq: float, dur_s: float = 0.22, slap: bool = False, vel: float = 0.8, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    length = int(dur_s * SR)
    t = np.arange(length, dtype=np.float64) / SR
    pf = freq * (1.0 + (0.65 if slap else 0.38) * np.exp(-t / 0.012))
    body = np.sin(2 * math.pi * np.cumsum(pf) / SR) * np.exp(-t / (0.065 if slap else 0.11))
    over = 0.24 * np.sin(2 * math.pi * freq * 1.62 * t) * np.exp(-t / 0.04)
    n = fft_bandpass(rng.standard_normal(length), low_hz=900, high_hz=4500, order=2)
    snap = n * np.exp(-t / (0.014 if slap else 0.008)) * (0.48 if slap else 0.16)
    return soft_sat((body + over + snap) * (1.0 - np.exp(-t / 0.0012)) * vel * 0.72, 1.15)


def synth_clave(freq: float = 2150.0, vel: float = 0.55) -> np.ndarray:
    length = int(0.08 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    sig = (
        np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.016)
        + 0.35 * np.sin(2 * math.pi * freq * 1.52 * t) * np.exp(-t / 0.009)
    )
    return sig * (1.0 - np.exp(-t / 0.0008)) * vel * 0.45


def synth_shaker(vel: float = 0.4, accent: bool = False, seed: int = 5) -> np.ndarray:
    rng = np.random.default_rng(seed)
    length = int(0.085 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    n = rng.standard_normal(length)
    filt = fft_bandpass(n, low_hz=4200, high_hz=12500, order=2)
    env = (1.0 - np.exp(-t / (0.005 if accent else 0.012))) * np.exp(-t / (0.024 if accent else 0.018))
    return filt * env * vel * (0.85 if accent else 0.58)


def synth_tambourine(vel: float = 0.45, seed: int = 9) -> np.ndarray:
    rng = np.random.default_rng(seed)
    length = int(0.18 * SR)
    t = np.arange(length, dtype=np.float64) / SR
    n = fft_bandpass(rng.standard_normal(length), low_hz=6200, high_hz=15000, order=2)
    # Metallic jingle shimmer bursts
    jingle = (
        0.3 * np.sin(2 * math.pi * 6820 * t)
        + 0.25 * np.sin(2 * math.pi * 8310 * t)
        + 0.2 * np.sin(2 * math.pi * 10140 * t)
    ) * np.exp(-t / 0.055)
    env = (1.0 - np.exp(-t / 0.002)) * np.exp(-t / 0.052)
    return (n * 0.72 + jingle * 0.35) * env * vel * 0.55


# ---------- Musical Data: 16-Bar Chord Progression ----------
# Each bar: (name, bass_root_midi, chord_midis[4]) — lush sunny tropical pop!
CHORDS: list[tuple[str, int, list[int]]] = [
    # Bars 1-4: | Cmaj7 | Am7 | Fmaj7 | G6 |
    ("Cmaj7", 48, [60, 64, 67, 71]),
    ("Am7",   45, [57, 60, 64, 67]),
    ("Fmaj7", 41, [57, 60, 64, 65]),
    ("G6",    43, [55, 59, 62, 64]),
    # Bars 5-8: | Cmaj7 | Em7 | Fmaj7 | G7sus4 -> G7 |
    ("Cmaj7", 48, [60, 64, 67, 71]),
    ("Em7",   40, [59, 62, 64, 67]),
    ("Fmaj7", 41, [57, 60, 64, 65]),
    ("G7",    43, [55, 60, 62, 65]),  # beats 3-4 resolve to B (59)
    # Bars 9-12 (bright lift / chorus): | Fmaj7 | G6 | Em7 | Am7 |
    ("Fmaj7", 41, [57, 60, 64, 69]),
    ("G6",    43, [59, 62, 64, 67]),
    ("Em7",   40, [59, 62, 64, 67]),
    ("Am7",   45, [57, 60, 64, 67]),
    # Bars 13-16 (turnaround): | Dm7 | Em7 | Fmaj7 | G13 |
    ("Dm7",   50, [57, 60, 62, 65]),
    ("Em7",   40, [59, 62, 64, 67]),
    ("Fmaj7", 41, [57, 60, 64, 65]),
    ("G13",   43, [55, 59, 64, 65]),
]


def chord_at(bar: int, beat_in_bar: float = 0.0) -> list[int]:
    if bar == 7 and beat_in_bar >= 2.0:
        return [55, 59, 62, 65]  # G7 resolution
    return CHORDS[bar][2]


def s16(bar: int, step_in_bar: int) -> int:
    return (bar * 16 + step_in_bar) * SAMPLES_PER_16TH


def s16_dur(steps: float) -> float:
    return (steps * SAMPLES_PER_16TH) / SR


# ---------- Stem Builders ----------

def build_nicolas(ir_room: np.ndarray) -> np.ndarray:
    """1. Nico: Catchy joyful marimba + soft vowel-synth vocal lead hook."""
    buf = empty_stereo()
    # (bar, step_16th, midi_note, steps_dur, vowel, vel)
    melody = [
        # Bars 1-2: bouncy cheerful call ("pa-ra-pa, pa-ra-pa-pa!")
        (0, 0,  76, 2.0, "a", 0.92), (0, 2,  79, 1.5, "a", 0.85), (0, 4,  84, 2.5, "e", 0.95),
        (0, 7,  83, 1.5, "a", 0.82), (0, 9,  79, 2.5, "o", 0.88), (0, 12, 76, 2.0, "a", 0.84), (0, 14, 79, 2.0, "e", 0.86),
        (1, 0,  76, 2.5, "a", 0.90), (1, 3,  72, 1.5, "o", 0.80), (1, 5,  76, 2.0, "a", 0.86),
        (1, 8,  79, 2.5, "e", 0.92), (1, 11, 76, 2.0, "a", 0.82), (1, 14, 74, 2.0, "o", 0.78),
        # Bars 3-4: sunny answer descending gracefully
        (2, 0,  72, 2.0, "a", 0.90), (2, 2,  76, 2.0, "a", 0.86), (2, 4,  77, 2.0, "e", 0.90), (2, 6,  79, 2.0, "a", 0.92),
        (2, 8,  81, 3.0, "a", 0.96), (2, 12, 79, 2.0, "o", 0.85), (2, 14, 76, 2.0, "a", 0.82),
        (3, 0,  74, 3.0, "a", 0.90), (3, 4,  76, 2.0, "e", 0.86), (3, 6,  74, 2.0, "o", 0.82),
        (3, 8,  71, 3.0, "o", 0.86), (3, 12, 74, 1.5, "a", 0.80), (3, 14, 76, 2.0, "a", 0.85),

        # Bars 5-6: hook variation lifting higher!
        (4, 0,  79, 2.0, "a", 0.94), (4, 2,  84, 2.0, "e", 0.96), (4, 4,  83, 2.0, "a", 0.90), (4, 6,  79, 2.0, "o", 0.86),
        (4, 8,  76, 2.5, "a", 0.88), (4, 11, 79, 2.0, "e", 0.85), (4, 14, 81, 2.0, "a", 0.90),
        (5, 0,  79, 3.0, "a", 0.94), (5, 4,  76, 2.0, "o", 0.85), (5, 6,  74, 2.0, "a", 0.82),
        (5, 8,  76, 2.0, "e", 0.88), (5, 10, 79, 2.5, "a", 0.92), (5, 14, 76, 2.0, "o", 0.82),
        # Bars 7-8: joyful cadence into chorus lift
        (6, 0,  77, 2.0, "a", 0.90), (6, 2,  81, 2.0, "a", 0.92), (6, 4,  84, 2.5, "e", 0.96), (6, 7,  81, 1.5, "a", 0.84),
        (6, 9,  79, 2.5, "o", 0.88), (6, 12, 77, 2.0, "a", 0.84), (6, 14, 76, 2.0, "e", 0.84),
        (7, 0,  74, 2.5, "a", 0.88), (7, 3,  76, 1.5, "e", 0.84), (7, 5,  79, 2.5, "a", 0.94),
        (7, 8,  74, 2.0, "o", 0.86), (7, 10, 76, 2.0, "a", 0.88), (7, 12, 79, 2.0, "e", 0.92), (7, 14, 81, 2.0, "a", 0.96),

        # Bars 9-12 (CHORUS LIFT! Big joyful singalong!)
        (8, 0,  84, 2.5, "a", 0.98), (8, 3,  81, 1.5, "e", 0.88), (8, 5,  79, 2.0, "a", 0.92),
        (8, 8,  81, 2.0, "a", 0.94), (8, 10, 84, 2.0, "e", 0.96), (8, 12, 88, 3.0, "a", 1.00),
        (9, 0,  86, 2.5, "a", 0.96), (9, 3,  83, 1.5, "o", 0.88), (9, 5,  79, 2.0, "a", 0.90),
        (9, 8,  83, 2.0, "e", 0.92), (9, 10, 86, 2.0, "a", 0.94), (9, 12, 83, 2.5, "o", 0.90),
        (10, 0, 83, 2.0, "e", 0.92), (10, 2, 79, 2.0, "a", 0.88), (10, 4, 83, 2.0, "a", 0.92), (10, 6, 86, 2.0, "e", 0.96),
        (10, 8, 84, 3.0, "a", 0.96), (10, 12, 79, 2.0, "o", 0.88), (10, 14, 76, 2.0, "a", 0.86),
        (11, 0, 81, 2.5, "a", 0.94), (11, 3, 79, 1.5, "o", 0.86), (11, 5, 76, 2.0, "a", 0.88),
        (11, 8, 72, 2.0, "o", 0.86), (11, 10, 76, 2.0, "a", 0.90), (11, 12, 79, 3.0, "e", 0.94),

        # Bars 13-16: turnaround & playful pickup back to bar 1
        (12, 0, 77, 2.0, "a", 0.90), (12, 2, 74, 2.0, "o", 0.86), (12, 4, 77, 2.0, "a", 0.90), (12, 6, 81, 2.0, "e", 0.92),
        (12, 8, 79, 3.0, "a", 0.92), (12, 12, 76, 2.0, "o", 0.84), (12, 14, 74, 2.0, "a", 0.82),
        (13, 0, 76, 2.0, "e", 0.90), (13, 2, 79, 2.0, "a", 0.92), (13, 4, 83, 2.5, "a", 0.95), (13, 7, 79, 1.5, "o", 0.84),
        (13, 9, 76, 2.5, "a", 0.88), (13, 12, 74, 2.0, "o", 0.84), (13, 14, 76, 2.0, "e", 0.86),
        (14, 0, 77, 2.0, "a", 0.92), (14, 2, 81, 2.0, "a", 0.94), (14, 4, 79, 2.0, "e", 0.90), (14, 6, 81, 2.0, "a", 0.94),
        (14, 8, 84, 3.0, "a", 0.96), (14, 12, 81, 2.0, "o", 0.88), (14, 14, 79, 2.0, "a", 0.86),
        (15, 0, 79, 2.0, "a", 0.92), (15, 2, 83, 2.0, "e", 0.94), (15, 4, 86, 2.0, "a", 0.96), (15, 6, 83, 2.0, "o", 0.88),
        (15, 8, 79, 2.0, "a", 0.90), (15, 10, 76, 2.0, "e", 0.88), (15, 12, 74, 1.5, "o", 0.84), (15, 14, 79, 2.0, "a", 0.92),
    ]
    for bar, step, midi, dur_st, vowel, vel in melody:
        f = midi_to_hz(midi)
        dur_s = s16_dur(dur_st)
        m_sig = synth_marimba(f, dur_s + 0.16, vel)
        v_sig = synth_vocal_lead(f, dur_s + 0.04, vel * 0.62, vowel)
        add_stereo_wrapped(buf, s16(bar, step), to_stereo(m_sig, -0.08))
        add_stereo_wrapped(buf, s16(bar, step), to_stereo(v_sig, 0.08))

    buf = fft_bandpass(buf, low_hz=180.0, high_hz=8500.0, order=2)
    buf = apply_circular_delay(buf, int(SAMPLES_PER_16TH * 3), feedback=0.26, wet=0.16, lp_hz=3600.0)
    buf = apply_circular_reverb(buf, ir_room, wet=0.18)
    return buf


def build_cassiano() -> np.ndarray:
    """2. Cassiano (Dad): Warm bouncy tropical electric bassline."""
    buf = empty_stereo()
    for bar in range(LOOP_BARS):
        _, root, chord = CHORDS[bar]
        fifth = root + 7
        octave = root + 12
        third = root + (3 if ("m7" in CHORDS[bar][0] and CHORDS[bar][0] != "Cmaj7") else 4)
        # Bouncy Brazilian root-fifth-octave groove (slight chorus push!)
        if bar in (8, 9, 10, 11):
            pattern = [
                (0, root, 3.0, 0.98), (3, fifth, 2.0, 0.78), (6, octave, 2.0, 0.88),
                (8, root, 3.0, 0.94), (11, third, 1.5, 0.74), (13, fifth, 2.5, 0.86),
            ]
        elif bar == 7:
            # G7sus4 -> G7 turnaround walk
            pattern = [
                (0, root, 3.0, 0.96), (4, root + 5, 2.0, 0.80), (6, fifth, 2.0, 0.85),
                (8, root, 2.5, 0.94), (11, third, 2.0, 0.82), (14, fifth, 2.0, 0.90),
            ]
        elif bar == 15:
            # Playful turnaround back to C
            pattern = [
                (0, root, 3.0, 0.96), (3, fifth, 2.0, 0.80), (6, root + 9, 2.0, 0.86),
                (8, fifth, 2.0, 0.88), (10, root + 4, 2.0, 0.82), (12, root + 2, 2.0, 0.80), (14, root, 2.0, 0.92),
            ]
        else:
            pattern = [
                (0, root, 3.2, 0.96), (3, octave, 1.8, 0.72), (6, fifth, 2.0, 0.84),
                (8, root, 2.8, 0.92), (11, fifth, 1.8, 0.76), (14, octave if bar % 2 == 0 else root + 2, 2.0, 0.80),
            ]
        for step, midi, dur_st, vel in pattern:
            # Keep bass comfortably inside warm electric bass range (E1–E3)
            m = midi
            while m < 40:
                m += 12
            while m > 58:
                m -= 12
            sig = synth_bass(midi_to_hz(m), s16_dur(dur_st) + 0.04, vel)
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(sig, 0.0))
    buf = fft_bandpass(buf, low_hz=42.0, high_hz=1200.0, order=2)
    return buf


def build_frida(ir_room: np.ndarray) -> np.ndarray:
    """3. Frida (#13 Mascot Pup!): Rhythmic pitched puppy boofs, paw taps & panting shaker."""
    buf = empty_stereo()
    for bar in range(LOOP_BARS):
        _, root, chord = CHORDS[bar]
        # Tune Frida's adorable boof/yap right into the chord tones!
        boof_midi = root + 12  # ~C4-G4 warm sweet spot
        if boof_midi < 55:
            boof_midi += 12
        yap_midi = chord[-1]
        if yap_midi < 64:
            yap_midi += 12

        # Bouncy paw-tap foundation
        for step, pitch, vel in [(0, 175, 0.56), (6, 210, 0.42), (8, 175, 0.54), (12, 225, 0.46)]:
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_paw_tap(pitch, vel, seed=bar * 17 + step), 0.14))

        # Cute rhythmic panting shaker on off-beats
        for step in (2, 6, 10, 14):
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_pant_shaker(0.32, bright=(step in (6, 14)), seed=bar * 31 + step), 0.24))

        # Signature rhythmic puppy barks!
        if bar % 2 == 0:
            add_stereo_wrapped(buf, s16(bar, 4), to_stereo(synth_frida_bark(midi_to_hz(boof_midi), 0.18, 0.85, "boof", seed=bar + 5), 0.16))
            add_stereo_wrapped(buf, s16(bar, 12), to_stereo(synth_frida_bark(midi_to_hz(boof_midi + 5), 0.17, 0.80, "boof", seed=bar + 15), 0.20))
        else:
            add_stereo_wrapped(buf, s16(bar, 4), to_stereo(synth_frida_bark(midi_to_hz(boof_midi), 0.17, 0.82, "boof", seed=bar + 9), 0.16))
            # Adorable double "yap-yap!" pickup
            add_stereo_wrapped(buf, s16(bar, 10), to_stereo(synth_frida_bark(midi_to_hz(yap_midi), 0.15, 0.78, "yap", seed=bar + 22), 0.22))
            add_stereo_wrapped(buf, s16(bar, 13), to_stereo(synth_frida_bark(midi_to_hz(yap_midi + 2), 0.14, 0.84, "yap", seed=bar + 33), 0.12))

        # Extra joyous chorus double-bark at bars 9 & 11
        if bar in (8, 10):
            add_stereo_wrapped(buf, s16(bar, 15), to_stereo(synth_frida_bark(midi_to_hz(yap_midi), 0.13, 0.72, "yap", seed=bar + 77), 0.20))

    buf = fft_bandpass(buf, low_hz=120.0, high_hz=7800.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.14)
    return buf


def build_isabella(ir_room: np.ndarray) -> np.ndarray:
    """4. Isabella: Sparkling warm celesta/kalimba arpeggios dancing above the chords."""
    buf = empty_stereo()
    for bar in range(LOOP_BARS):
        # Sparkly 8th-note ascending/descending arpeggio
        chord = chord_at(bar, 0.0)
        arp = [chord[0] + 12, chord[1] + 12, chord[2] + 12, chord[3] + 12,
               chord[2] + 12, chord[1] + 12, chord[3] + 12, chord[0] + 24]
        for i, midi in enumerate(arp):
            step = i * 2
            if bar == 7 and i >= 4:
                c2 = chord_at(bar, 2.0)
                midi = c2[i % 4] + 12
            pan = -0.36 if i % 2 == 0 else 0.36
            vel = 0.78 if i in (0, 3, 7) else 0.56
            if bar in (8, 9, 10, 11):
                vel *= 1.1
            sig = synth_celesta(midi_to_hz(midi), 0.65, vel)
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(sig, pan))
    buf = fft_bandpass(buf, low_hz=280.0, high_hz=11000.0, order=2)
    buf = apply_circular_delay(buf, int(SAMPLES_PER_16TH * 3), feedback=0.30, wet=0.22, lp_hz=4800.0)
    buf = apply_circular_reverb(buf, ir_room, wet=0.24)
    return buf


def build_hermes(ir_room: np.ndarray) -> np.ndarray:
    """5. Hermes (Grandpa): Warm jolly muted brass / flugelhorn counter-melody stabs."""
    buf = empty_stereo()
    stabs = [
        (0, 6, [64, 67], 2.0, 0.76), (0, 10, [67, 71], 2.0, 0.72),
        (1, 12, [64, 69], 2.5, 0.80),
        (2, 6, [65, 69], 2.0, 0.78), (2, 12, [69, 72], 2.5, 0.82),
        (3, 4, [62, 67], 2.5, 0.80), (3, 10, [67, 71], 3.0, 0.84),
        (4, 6, [64, 67], 2.0, 0.76), (4, 12, [67, 72], 2.5, 0.82),
        (5, 8, [62, 67], 3.0, 0.78), (5, 13, [64, 67], 2.0, 0.74),
        (6, 4, [65, 69], 2.0, 0.80), (6, 10, [69, 72], 2.5, 0.84),
        (7, 0, [62, 67], 2.5, 0.86), (7, 8, [59, 65], 2.5, 0.82), (7, 12, [62, 67], 3.0, 0.88),
        # Chorus lush horn lifts!
        (8, 0, [65, 69, 72], 3.0, 0.82), (8, 8, [64, 69], 3.0, 0.78),
        (9, 0, [62, 67, 71], 3.0, 0.84), (9, 8, [64, 67], 3.0, 0.78),
        (10, 0, [64, 67, 71], 3.0, 0.82), (10, 10, [62, 67], 2.5, 0.78),
        (11, 0, [60, 64, 69], 3.5, 0.84), (11, 10, [64, 69], 2.5, 0.80),
        (12, 4, [62, 65, 69], 2.5, 0.78), (12, 12, [65, 69], 2.5, 0.78),
        (13, 4, [64, 67, 71], 2.5, 0.80), (13, 12, [62, 67], 2.5, 0.78),
        (14, 0, [65, 69], 3.0, 0.82), (14, 8, [64, 69], 3.0, 0.78),
        (15, 0, [62, 67, 71], 2.5, 0.84), (15, 6, [64, 67], 2.5, 0.80), (15, 11, [67, 71], 3.0, 0.86),
    ]
    for bar, step, notes, dur_st, vel in stabs:
        per_note_vel = vel / math.sqrt(len(notes))
        for m in notes:
            sig = synth_brass(midi_to_hz(m - 12 if m >= 70 else m), s16_dur(dur_st) + 0.08, per_note_vel)
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(sig, -0.32))
    buf = fft_bandpass(buf, low_hz=170.0, high_hz=4200.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.22)
    return buf


def build_lia(ir_room: np.ndarray) -> np.ndarray:
    """6. Lia (Grandma): Lush Rhodes electric piano jazz-pop chords with gentle tremolo."""
    buf = empty_stereo()
    # Sunny Brazilian bossa-pop comping pattern
    comp = [(0, 3.5, 0.88), (6, 2.0, 0.70), (10, 2.5, 0.80), (14, 2.0, 0.66)]
    for bar in range(LOOP_BARS):
        for step, dur_st, vel in comp:
            notes = chord_at(bar, step / 4.0)
            for idx, midi in enumerate(notes):
                # Subtle micro-strum feel
                strum = idx * int(0.011 * SR)
                pan = -0.26 + (idx / max(1, len(notes) - 1)) * 0.52
                sig = synth_rhodes(midi_to_hz(midi), s16_dur(dur_st) + 0.25, vel * (0.95 - idx * 0.05))
                add_stereo_wrapped(buf, s16(bar, step) + strum, to_stereo(sig, pan))
    # Gentle warm stereo panning tremolo synchronized to 8th-note groove
    t = np.arange(N, dtype=np.float64) / SR
    trem_rate = (BPM / 60.0) * 1.5  # lush dotted-quarter sway
    buf[:, 0] *= 0.88 + 0.12 * np.sin(2 * math.pi * trem_rate * t)
    buf[:, 1] *= 0.88 + 0.12 * np.sin(2 * math.pi * trem_rate * t + math.pi)
    buf = fft_bandpass(buf, low_hz=150.0, high_hz=6800.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.22)
    return buf


def build_anselmo(ir_room: np.ndarray) -> np.ndarray:
    """7. Anselmo (Grandpa): Playful breezy woodwind/accordion counter-line."""
    buf = empty_stereo()
    phrases = [
        (0, 8, 72, 2.0), (0, 10, 74, 2.0), (0, 12, 76, 3.0),
        (1, 4, 72, 2.0), (1, 8, 69, 3.0), (1, 14, 72, 2.0),
        (2, 4, 74, 2.0), (2, 8, 72, 3.0), (2, 12, 69, 2.5),
        (3, 2, 71, 2.0), (3, 6, 74, 2.0), (3, 10, 71, 3.0),
        (4, 4, 76, 2.0), (4, 8, 79, 2.5), (4, 12, 76, 2.5),
        (5, 2, 74, 2.0), (5, 6, 71, 2.5), (5, 10, 74, 2.5),
        (6, 0, 72, 2.0), (6, 4, 76, 2.0), (6, 8, 77, 3.0), (6, 12, 76, 2.0),
        (7, 0, 74, 3.0), (7, 6, 72, 2.0), (7, 10, 71, 2.5), (7, 14, 74, 2.0),
        # Chorus counter-line dancing a 3rd below/around Nico
        (8, 0, 77, 3.0), (8, 4, 76, 2.0), (8, 8, 72, 2.5), (8, 12, 77, 2.5),
        (9, 0, 79, 3.0), (9, 4, 76, 2.0), (9, 8, 74, 2.5), (9, 12, 79, 2.5),
        (10, 0, 76, 3.0), (10, 4, 74, 2.0), (10, 8, 71, 3.0), (10, 12, 74, 2.5),
        (11, 0, 72, 3.0), (11, 4, 76, 2.0), (11, 8, 69, 3.0), (11, 12, 72, 2.5),
        (12, 0, 74, 2.5), (12, 4, 77, 2.5), (12, 8, 76, 3.0), (12, 12, 74, 2.0),
        (13, 0, 71, 2.5), (13, 4, 74, 2.5), (13, 8, 76, 3.0), (13, 12, 71, 2.0),
        (14, 0, 72, 2.5), (14, 4, 76, 2.5), (14, 8, 77, 3.0), (14, 12, 74, 2.0),
        (15, 0, 74, 2.0), (15, 4, 76, 2.0), (15, 8, 74, 2.0), (15, 12, 71, 2.5),
    ]
    for bar, step, midi, dur_st in phrases:
        sig = synth_accordion(midi_to_hz(midi), s16_dur(dur_st) + 0.05, 0.78)
        add_stereo_wrapped(buf, s16(bar, step), to_stereo(sig, 0.30))
    buf = fft_bandpass(buf, low_hz=260.0, high_hz=5600.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.22)
    return buf


def build_erica(ir_room: np.ndarray) -> np.ndarray:
    """8. Erica (Grandma): Warm pizzicato harp ripples spanning the chords."""
    buf = empty_stereo()
    for bar in range(LOOP_BARS):
        chord = chord_at(bar, 0.0)
        # Lush harp sweep on beat 1 & gentle reverse ripple on beat 3.5
        sweep = [chord[0], chord[1], chord[2], chord[3], chord[0] + 12, chord[2] + 12]
        for i, m in enumerate(sweep):
            off = s16(bar, 0) + i * int(0.042 * SR)
            pan = -0.45 + (i / (len(sweep) - 1)) * 0.65
            add_stereo_wrapped(buf, off, to_stereo(synth_harp(midi_to_hz(m), 0.95, 0.72), pan))
        if bar % 2 == 1 or bar in (8, 9, 10, 11):
            c2 = chord_at(bar, 2.0)
            rev = [c2[3] + 12, c2[2] + 12, c2[1] + 12, c2[0] + 12]
            for i, m in enumerate(rev):
                off = s16(bar, 10) + i * int(0.048 * SR)
                pan = 0.25 - (i / (len(rev) - 1)) * 0.65
                add_stereo_wrapped(buf, off, to_stereo(synth_harp(midi_to_hz(m), 0.85, 0.62), pan))
    buf = fft_bandpass(buf, low_hz=180.0, high_hz=8500.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.30)
    return buf


def build_henrique(ir_room: np.ndarray) -> np.ndarray:
    """9. Henrique (Uncle): Upbeat Brazilian conga/bongo/clave/kick hand-drum groove."""
    buf = empty_stereo()
    for bar in range(LOOP_BARS):
        # Warm soft tropical kick pulse (four-on-floor lite with cheerful bounce)
        for step, vel in [(0, 0.92), (8, 0.86), (14, 0.42 if bar % 2 == 1 else 0.0)]:
            if vel > 0:
                add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_soft_kick(vel), 0.0))

        # Authentic upbeat tumbao-inspired conga & bongo groove!
        conga_hits = [
            (0, 195, False, 0.56, -0.22),
            (2, 265, False, 0.48,  0.22),
            (4, 240, True,  0.76, -0.18),  # crisp slap on 2!
            (7, 295, False, 0.58,  0.28),
            (10, 215, False, 0.72, -0.20),
            (12, 245, True,  0.78,  0.18),  # crisp slap on 4!
            (14, 285, False, 0.60,  0.28),
        ]
        for step, f, slap, vel, pan in conga_hits:
            add_stereo_wrapped(buf, s16(bar, step), to_stereo(synth_conga(f, 0.22, slap, vel, seed=bar * 23 + step), pan))

        # Joyful Brazilian bossa-pop clave pattern (2-bar phrase!)
        clave_steps = [0, 3, 6, 10, 12] if bar % 2 == 0 else [2, 6, 10, 14]
        for st in clave_steps:
            add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_clave(2120 + (st % 2) * 140, 0.40), -0.34 if st % 4 == 0 else 0.34))

        # Extra energetic fill on bars 8 & 16!
        if bar in (7, 15):
            for st, f, slap, vel in [(11, 310, False, 0.65), (13, 275, True, 0.72), (15, 225, True, 0.80)]:
                add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_conga(f, 0.16, slap, vel, seed=bar * 97 + st), 0.05))

    buf = fft_bandpass(buf, low_hz=45.0, high_hz=9000.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.10)
    return buf


def build_nicole(ir_room: np.ndarray) -> np.ndarray:
    """10. Nicole (Aunt): Soaring sunny tropical flute/whistle answering Nico's melody."""
    buf = empty_stereo()
    notes = [
        # Playful breathy answers in bars 1-8
        (0, 12, 84, 2.0), (0, 14, 83, 2.0),
        (1, 0, 79, 4.0), (1, 10, 81, 2.5), (1, 13, 84, 2.5),
        (2, 12, 84, 2.0), (2, 14, 81, 2.0),
        (3, 0, 79, 3.0), (3, 4, 83, 3.0), (3, 10, 79, 4.0),
        (4, 12, 88, 2.0), (4, 14, 86, 2.0),
        (5, 0, 83, 4.0), (5, 10, 79, 3.0), (5, 14, 83, 2.0),
        (6, 12, 81, 2.0), (6, 14, 84, 2.0),
        (7, 0, 86, 3.5), (7, 6, 83, 2.5), (7, 10, 79, 4.0),
        # Soaring bright chorus flute harmony!
        (8, 0, 88, 4.0), (8, 6, 86, 2.0), (8, 8, 84, 4.0), (8, 12, 81, 3.0),
        (9, 0, 83, 4.0), (9, 6, 86, 2.0), (9, 8, 83, 4.0), (9, 12, 79, 3.0),
        (10, 0, 86, 3.0), (10, 4, 83, 3.0), (10, 8, 79, 4.0), (10, 12, 83, 3.0),
        (11, 0, 84, 4.0), (11, 6, 81, 2.0), (11, 8, 76, 4.0), (11, 13, 79, 2.5),
        # Graceful turnaround
        (12, 4, 81, 2.5), (12, 8, 84, 3.5), (12, 13, 81, 2.0),
        (13, 4, 83, 2.5), (13, 8, 86, 3.5), (13, 13, 83, 2.0),
        (14, 0, 84, 3.0), (14, 6, 81, 2.0), (14, 10, 84, 4.0),
        (15, 0, 86, 3.0), (15, 4, 83, 2.5), (15, 8, 79, 3.5), (15, 13, 83, 2.5),
    ]
    for bar, step, midi, dur_st in notes:
        sig = synth_flute(midi_to_hz(midi), s16_dur(dur_st) + 0.12, 0.78, seed=bar * 41 + step)
        add_stereo_wrapped(buf, s16(bar, step), to_stereo(sig, 0.26))
    buf = fft_bandpass(buf, low_hz=420.0, high_hz=10000.0, order=2)
    buf = apply_circular_delay(buf, int(SAMPLES_PER_16TH * 3), feedback=0.28, wet=0.20, lp_hz=4400.0)
    buf = apply_circular_reverb(buf, ir_room, wet=0.28)
    return buf


def build_laura(ir_room: np.ndarray) -> np.ndarray:
    """11. Laura (Cousin): Bright upbeat pop-pluck synth hook sparkling on grooves & choruses."""
    buf = empty_stereo()
    for bar in range(LOOP_BARS):
        chord = chord_at(bar, 0.0)
        if bar in (8, 9, 10, 11):
            # Energetic pop-pluck chorus rhythm!
            pattern = [0, 3, 6, 8, 10, 12, 14, 15]
        else:
            pattern = [2, 6, 10, 14]  # upbeat bouncy off-beats
        for i, st in enumerate(pattern):
            c = chord_at(bar, st / 4.0)
            midi = c[(i + bar) % len(c)] + (12 if i % 2 == 1 else 0)
            pan = -0.26 if i % 2 == 0 else 0.26
            vel = 0.80 if bar in (8, 9, 10, 11) else 0.66
            add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_pluck(midi_to_hz(midi), 0.28, vel), pan))
    buf = fft_bandpass(buf, low_hz=260.0, high_hz=9500.0, order=2)
    buf = apply_circular_delay(buf, int(SAMPLES_PER_16TH * 2), feedback=0.24, wet=0.18, lp_hz=4500.0)
    buf = apply_circular_reverb(buf, ir_room, wet=0.18)
    return buf


def build_helena(ir_room: np.ndarray) -> np.ndarray:
    """12. Helena (Little Cousin): Twinkling high glockenspiel chimes on cheerful off-beats."""
    buf = empty_stereo()
    for bar in range(LOOP_BARS):
        chord = chord_at(bar, 0.0)
        hits = [(2, 3), (6, 2), (10, 3), (14, 1)]
        for idx, (st, ci) in enumerate(hits):
            c = chord_at(bar, st / 4.0)
            midi = c[ci % len(c)] + 24  # bright sparkly high register!
            if midi > 96:
                midi -= 12
            pan = 0.36 - (idx % 2) * 0.22
            add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_glock(midi_to_hz(midi), 0.65, 0.68), pan))
        # Cute cascading sparkle bell on every 4th bar end
        if bar % 4 == 3:
            for k, m in enumerate([91, 88, 84, 79]):
                add_stereo_wrapped(buf, s16(bar, 12 + k), to_stereo(synth_glock(midi_to_hz(m), 0.55, 0.58), 0.38 - k * 0.2))
    buf = fft_bandpass(buf, low_hz=600.0, high_hz=14000.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.28)
    return buf


def build_tita(ir_room: np.ndarray) -> np.ndarray:
    """13. Tita (Great-Aunt): Cozy swinging shaker, tambourine shimmer & warm angelic choir pad."""
    buf = empty_stereo()
    # Warm angelic choir pad across every bar
    for bar in range(LOOP_BARS):
        chord = chord_at(bar, 0.0)
        pad_dur = s16_dur(16) + 0.35
        for i, m in enumerate(chord):
            pan = -0.35 + (i / max(1, len(chord) - 1)) * 0.70
            # Soft warm vocal register
            midi = m
            if midi < 57:
                midi += 12
            vel = 0.68 if bar in (8, 9, 10, 11) else 0.50
            add_stereo_wrapped(buf, s16(bar, 0), to_stereo(synth_choir_pad(midi_to_hz(midi), pad_dur, vel), pan))

    # Gentle swinging 16th-note shaker + sparkling tambourine on 2 & 4
    swing_shift = int(SAMPLES_PER_16TH * 0.14)
    for bar in range(LOOP_BARS):
        for st in range(16):
            off = swing_shift if st % 2 == 1 else 0
            accent = st in (0, 4, 8, 12)
            vel = 0.42 if accent else (0.28 if st % 2 == 0 else 0.22)
            pan = -0.40 if st % 2 == 0 else 0.40
            add_stereo_wrapped(buf, s16(bar, st) + off, to_stereo(synth_shaker(vel, accent, seed=bar * 43 + st), pan))
        # Tambourine shimmer on 2 & 4 (and all 4 beats in chorus!)
        tamb_steps = (4, 12) if bar not in (8, 9, 10, 11) else (0, 4, 8, 12)
        for st in tamb_steps:
            add_stereo_wrapped(buf, s16(bar, st), to_stereo(synth_tambourine(0.42, seed=bar * 59 + st), 0.32 if st % 8 == 4 else -0.32))

    buf = fft_bandpass(buf, low_hz=180.0, high_hz=14500.0, order=2)
    buf = apply_circular_reverb(buf, ir_room, wet=0.26)
    return buf


# ---------- SFX Builders ----------

def sfx_coin() -> np.ndarray:
    d = int(0.48 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_glock(midi_to_hz(88), 0.32, 0.85), -0.1))
    add_stereo_wrapped(buf, int(0.065 * SR), to_stereo(synth_glock(midi_to_hz(95), 0.38, 0.95), 0.1))
    return buf


def sfx_bake() -> np.ndarray:
    d = int(0.62 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_paw_tap(220, 0.75, seed=3), 0.0))
    for i, m in enumerate([72, 76, 79, 84]):
        add_stereo_wrapped(buf, int((0.05 + i * 0.065) * SR), to_stereo(synth_marimba(midi_to_hz(m), 0.35, 0.75), -0.15 + i * 0.1))
    add_stereo_wrapped(buf, int(0.28 * SR), to_stereo(synth_glock(midi_to_hz(91), 0.32, 0.65), 0.0))
    return buf


def sfx_feed() -> np.ndarray:
    d = int(0.56 * SR)
    buf = empty_stereo(d)
    # Cute "nom-nom!" + happy chime
    add_stereo_wrapped(buf, 0, to_stereo(synth_marimba(midi_to_hz(67), 0.12, 0.75), -0.1))
    add_stereo_wrapped(buf, int(0.11 * SR), to_stereo(synth_marimba(midi_to_hz(72), 0.14, 0.80), 0.1))
    add_stereo_wrapped(buf, int(0.22 * SR), to_stereo(synth_celesta(midi_to_hz(79), 0.32, 0.85), -0.08))
    add_stereo_wrapped(buf, int(0.29 * SR), to_stereo(synth_celesta(midi_to_hz(84), 0.26, 0.90), 0.08))
    return buf


def sfx_hatch() -> np.ndarray:
    d = int(1.05 * SR)
    buf = empty_stereo(d)
    # Egg wiggle taps -> pop -> celebratory Cmaj9 fanfare!
    add_stereo_wrapped(buf, 0, to_stereo(synth_clave(1400, 0.7), -0.15))
    add_stereo_wrapped(buf, int(0.11 * SR), to_stereo(synth_clave(1680, 0.8), 0.15))
    add_stereo_wrapped(buf, int(0.22 * SR), to_stereo(synth_paw_tap(280, 0.95, seed=8), 0.0))
    for i, m in enumerate([60, 64, 67, 71, 74, 79, 84]):
        off = int((0.26 + i * 0.065) * SR)
        add_stereo_wrapped(buf, off, to_stereo(synth_celesta(midi_to_hz(m), 0.65, 0.78), -0.3 + i * 0.1))
        add_stereo_wrapped(buf, off, to_stereo(synth_harp(midi_to_hz(m - 12), 0.65, 0.55), 0.2 - i * 0.06))
    return buf


def sfx_place() -> np.ndarray:
    d = int(0.38 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_paw_tap(165, 0.9, seed=14), 0.0))
    add_stereo_wrapped(buf, int(0.03 * SR), to_stereo(synth_marimba(midi_to_hz(72), 0.26, 0.85), -0.1))
    add_stereo_wrapped(buf, int(0.09 * SR), to_stereo(synth_marimba(midi_to_hz(79), 0.26, 0.75), 0.1))
    return buf


def sfx_clear() -> np.ndarray:
    d = int(0.55 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_pant_shaker(0.8, bright=True, seed=44), -0.2))
    add_stereo_wrapped(buf, int(0.05 * SR), to_stereo(synth_paw_tap(240, 0.8, seed=45), 0.0))
    for i, m in enumerate([76, 81, 84]):
        add_stereo_wrapped(buf, int((0.10 + i * 0.07) * SR), to_stereo(synth_glock(midi_to_hz(m), 0.36, 0.72), 0.2 - i * 0.2))
    return buf


def sfx_party() -> np.ndarray:
    d = int(0.95 * SR)
    buf = empty_stereo(d)
    # Joyful upbeat flute whistle rise + confetti burst chord!
    for i, m in enumerate([72, 76, 79, 84, 88]):
        add_stereo_wrapped(buf, int(i * 0.055 * SR), to_stereo(synth_pluck(midi_to_hz(m), 0.35, 0.82), -0.3 + i * 0.15))
    for m in [60, 64, 67, 71, 74]:
        add_stereo_wrapped(buf, int(0.26 * SR), to_stereo(synth_brass(midi_to_hz(m), 0.52, 0.45), 0.0))
    add_stereo_wrapped(buf, int(0.26 * SR), to_stereo(synth_tambourine(0.85, seed=77), 0.25))
    add_stereo_wrapped(buf, int(0.32 * SR), to_stereo(synth_glock(midi_to_hz(96), 0.55, 0.75), -0.25))
    return buf


def sfx_tap() -> np.ndarray:
    d = int(0.18 * SR)
    buf = empty_stereo(d)
    add_stereo_wrapped(buf, 0, to_stereo(synth_marimba(midi_to_hz(79), 0.16, 0.72), 0.0))
    return buf


def sfx_levelup() -> np.ndarray:
    d = int(1.10 * SR)
    buf = empty_stereo(d)
    for i, m in enumerate([60, 64, 67, 72, 76, 79, 84]):
        off = int(i * 0.072 * SR)
        add_stereo_wrapped(buf, off, to_stereo(synth_brass(midi_to_hz(m - 12 if m >= 76 else m), 0.42, 0.52), -0.2 + i * 0.06))
        add_stereo_wrapped(buf, off, to_stereo(synth_glock(midi_to_hz(m + 12 if m < 79 else m), 0.55, 0.65), 0.2 - i * 0.06))
    add_stereo_wrapped(buf, int(0.45 * SR), to_stereo(synth_tambourine(0.65, seed=99), 0.0))
    return buf


# ---------- I/O & Normalization ----------

def peak_and_rms_db(buf: np.ndarray) -> tuple[float, float]:
    pk = float(np.max(np.abs(buf)))
    rms = float(np.sqrt(np.mean(buf ** 2)))
    return lin_to_db(pk), lin_to_db(rms)


def normalize_to_peak_and_rms(buf: np.ndarray, target_rms_db: float, max_peak_db: float = -3.2) -> np.ndarray:
    pk, rms = peak_and_rms_db(buf)
    if pk < 1e-9 or rms < -90:
        return buf
    gain_db = target_rms_db - rms
    # Cap so peak never exceeds max_peak_db
    if pk + gain_db > max_peak_db:
        gain_db = max_peak_db - pk
    return buf * db_to_lin(gain_db)


def write_wav_16bit(path: Path, buf: np.ndarray) -> None:
    clipped = np.clip(buf, -0.9999, 0.9999)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def encode_m4a(wav_path: Path, out_m4a: Path, bitrate: int = 96000) -> None:
    cmd = [
        "/usr/bin/afconvert",
        "-f", "m4af",
        "-d", "aac",
        "-b", str(bitrate),
        "-q", "127",
        str(wav_path),
        str(out_m4a),
    ]
    subprocess.run(cmd, check=True)


def main() -> None:
    OUT_STEMS.mkdir(parents=True, exist_ok=True)
    OUT_SFX.mkdir(parents=True, exist_ok=True)

    print(f"Generating My Singing Nico audio @ {BPM} BPM, {LOOP_BARS} bars = {DURATION:.6f}s ({N:,} samples exact)")
    ir_room = make_reverb_ir(decay_s=1.35, predelay_s=0.016, damp_hz=5200.0, seed=101)
    ir_lush = make_reverb_ir(decay_s=1.85, predelay_s=0.022, damp_hz=4400.0, seed=202)

    # Musical balance: target RMS dBFS per stem (Round 2: lift helena/frida/tita so all 13 shine!)
    stem_specs = [
        ("nicolas",  lambda: build_nicolas(ir_room),  -16.0),
        ("cassiano", build_cassiano,                  -17.8),
        ("frida",    lambda: build_frida(ir_room),    -16.6),
        ("isabella", lambda: build_isabella(ir_lush), -19.5),
        ("hermes",   lambda: build_hermes(ir_room),   -19.5),
        ("lia",      lambda: build_lia(ir_room),      -19.0),
        ("anselmo",  lambda: build_anselmo(ir_room),  -20.0),
        ("erica",    lambda: build_erica(ir_lush),    -20.5),
        ("henrique", lambda: build_henrique(ir_room), -17.8),
        ("nicole",   lambda: build_nicole(ir_lush),   -19.5),
        ("laura",    lambda: build_laura(ir_room),    -20.0),
        ("helena",   lambda: build_helena(ir_lush),   -17.8),
        ("tita",     lambda: build_tita(ir_lush),     -17.4),
    ]

    stems: dict[str, np.ndarray] = {}
    for sid, fn, target_rms_db in stem_specs:
        raw = fn()
        assert raw.shape == (N, 2), f"{sid} wrong shape: {raw.shape}"
        # Gentle transient taming (preserves dynamics while preventing one spike from stealing headroom)
        pk_r, rms_r = peak_and_rms_db(raw)
        if pk_r - rms_r > 12.2:
            raw = soft_sat(raw / max(1e-9, db_to_lin(rms_r + 12.2)), 1.12) * db_to_lin(rms_r + 12.2)
        stems[sid] = normalize_to_peak_and_rms(raw, target_rms_db=target_rms_db, max_peak_db=-3.2)

    # Check full 13-stem summed mix headroom
    full_mix = empty_stereo()
    for s in stems.values():
        full_mix += s

    # Ensure full 13-stem summed mix stays cleanly <= -1.2 dBFS with 0.0000% clipping
    mix_pk_db, mix_rms_db = peak_and_rms_db(full_mix)
    TARGET_MIX_PEAK_DB = -1.35
    if mix_pk_db > TARGET_MIX_PEAK_DB:
        scale_db = TARGET_MIX_PEAK_DB - mix_pk_db
        scale_lin = db_to_lin(scale_db)
        print(f"Scaling all 13 stems uniformly by {scale_db:+.2f} dB so summed mix peaks at {TARGET_MIX_PEAK_DB:.2f} dBFS")
        for sid in stems:
            stems[sid] *= scale_lin
        full_mix *= scale_lin
        mix_pk_db, mix_rms_db = peak_and_rms_db(full_mix)

    clipped_samples = int(np.sum(np.abs(full_mix) >= 0.9999))
    assert clipped_samples == 0, f"Detected {clipped_samples} clipped samples in summed mix!"
    assert mix_pk_db <= -1.2, f"Summed mix too hot: {mix_pk_db:.2f} dBFS"

    # Verify zero clipping on mix and every stem
    assert mix_pk_db < -1.0, f"Summed mix too hot: {mix_pk_db:.2f} dBFS"

    total_bytes = 0
    print("\n=== STEM REPORT ===")
    print(f"{'Stem':<12} {'Dur(s)':>8} {'Peak(dB)':>9} {'RMS(dB)':>9} {'Size(KB)':>9}")
    print("-" * 52)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for sid, _, _ in stem_specs:
            buf = stems[sid]
            pk_db, rms_db = peak_and_rms_db(buf)
            assert pk_db <= -3.0, f"{sid} peak {pk_db:.2f} exceeds -3.0 dBFS"
            wav_p = tmp_dir / f"{sid}.wav"
            out_p = OUT_STEMS / f"{sid}.m4a"
            write_wav_16bit(wav_p, buf)
            encode_m4a(wav_p, out_p, bitrate=96000)
            sz = out_p.stat().st_size
            total_bytes += sz
            print(f"{sid:<12} {buf.shape[0]/SR:>8.3f} {pk_db:>9.2f} {rms_db:>9.2f} {sz/1024:>9.1f}")

        print("-" * 52)
        print(f"{'SUMMED MIX':<12} {DURATION:>8.3f} {mix_pk_db:>9.2f} {mix_rms_db:>9.2f} {'(virtual)':>9}")

        sfx_specs = [
            ("coin",    sfx_coin,    -3.2),
            ("bake",    sfx_bake,    -3.2),
            ("feed",    sfx_feed,    -3.2),
            ("hatch",   sfx_hatch,   -3.0),
            ("place",   sfx_place,   -3.2),
            ("clear",   sfx_clear,   -3.2),
            ("party",   sfx_party,   -3.0),
            ("tap",     sfx_tap,     -4.0),
            ("levelup", sfx_levelup, -3.0),
        ]
        print("\n=== SFX REPORT ===")
        print(f"{'SFX':<12} {'Dur(s)':>8} {'Peak(dB)':>9} {'RMS(dB)':>9} {'Size(KB)':>9}")
        print("-" * 52)
        for sname, fn, target_pk in sfx_specs:
            raw = fn()
            pk, _ = peak_and_rms_db(raw)
            buf = raw * db_to_lin(target_pk - pk) if pk > -90 else raw
            pk_db, rms_db = peak_and_rms_db(buf)
            wav_p = tmp_dir / f"{sname}.wav"
            out_p = OUT_SFX / f"{sname}.m4a"
            write_wav_16bit(wav_p, buf)
            encode_m4a(wav_p, out_p, bitrate=96000)
            sz = out_p.stat().st_size
            total_bytes += sz
            print(f"{sname:<12} {buf.shape[0]/SR:>8.3f} {pk_db:>9.2f} {rms_db:>9.2f} {sz/1024:>9.1f}")

    print("-" * 52)
    print(f"TOTAL AUDIO SIZE: {total_bytes / (1024 * 1024):.2f} MB ({total_bytes:,} bytes)")


if __name__ == "__main__":
    main()
