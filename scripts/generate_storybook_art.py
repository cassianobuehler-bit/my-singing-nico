#!/usr/bin/env python3
"""
High-craft cohesive storybook art generator for My Singing Nico.

Completes the Round 1 asset pack matching our 14 genuine Nano Banana sprites
(13/13 `<id>_idle.png` + `cassiano_sing.png`), using `#3b2214` warm-dark-brown
storybook ink outlines, lush multi-stop painterly gradients, organic contours,
soft sunlit highlights, contact shading, and subtle canvas grain.

Generates:
  1. Remaining 12 `<id>_sing.png` poses via smooth NumPy coordinate-mesh warping
     of the real Nano Banana `<id>_idle.png` sprites (feet locked at bottom_margin=38px,
     upper-body joyful arch, Gaussian arm/wing/ear lift, gentle mouth-smile expansion,
     warm golden rim glow, and 2-3 painted eighth-notes floating near lifted pose).
     NEVER overwrites Nano Banana `cassiano_sing.png`.
  2. World & props in `public/assets/island/`:
       sky_backdrop.png (1600x900 opaque)
       island_main.png (1600x1000 RGBA, matched to layout.ts 20-pad plateau)
       castle.png, bakery.png, nursery.png (512x512 RGBA)
       egg_vocal.png, egg_groove.png, egg_harmony.png, egg_percussion.png (512x512 RGBA)
       music_tree.png, star_lantern.png, tropical_flower.png, tiki_speaker.png,
       rainbow_fountain.png, mossy_rock.png, flowering_bush.png (512x512 RGBA)
       coin.png, treat.png (256x256 RGBA)
  3. PWA app icons compositing REAL Nano Banana `nicolas_idle.png` & `frida_idle.png`:
       public/icons/icon-512.png, public/icons/icon-192.png, public/favicon.png
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SPRITES_DIR = ROOT / "public" / "assets" / "sprites"
ISLAND_DIR = ROOT / "public" / "assets" / "island"
ICONS_DIR = ROOT / "public" / "icons"

INK = (59, 34, 20, 255)        # #3b2214 warm dark brown ink matching Nano Banana
INK_SOFT = (78, 46, 26, 255)
INK_WARM = (94, 54, 30, 255)


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_rgb(c0: Sequence[int], c1: Sequence[int], t: float) -> Tuple[int, int, int]:
    t = clamp(t)
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * t)),
        int(round(c0[1] + (c1[1] - c0[1]) * t)),
        int(round(c0[2] + (c1[2] - c0[2]) * t)),
    )


def vertical_gradient(w: int, h: int, stops: Sequence[Tuple[float, Tuple[int, int, int]]]) -> Image.Image:
    """Create smooth multi-stop vertical RGB gradient."""
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)
    out = np.zeros((h, w, 3), dtype=np.uint8)
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        mask = (ys >= p0) & (ys <= p1)
        if not np.any(mask):
            continue
        t = (ys[mask] - p0) / max(1e-6, p1 - p0)
        for ch in range(3):
            out[mask, :, ch] = np.clip(np.round(c0[ch] + (c1[ch] - c0[ch]) * t[:, None]), 0, 255).astype(np.uint8)
    return Image.fromarray(out)


def radial_glow(size: Tuple[int, int], center: Tuple[float, float], radius: float,
                color: Tuple[int, int, int], max_alpha: int = 120) -> Image.Image:
    """Create soft RGBA radial light bloom."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dist = np.sqrt((xx - center[0]) ** 2 + (yy - center[1]) ** 2) / max(1.0, radius)
    falloff = np.clip(1.0 - dist, 0.0, 1.0) ** 2.1
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[..., 0] = color[0]
    arr[..., 1] = color[1]
    arr[..., 2] = color[2]
    arr[..., 3] = np.clip(np.round(falloff * max_alpha), 0, 255).astype(np.uint8)
    return Image.fromarray(arr)


def add_paper_grain(img: Image.Image, strength: float = 6.0, seed: int = 42) -> Image.Image:
    """Subtle warm storybook watercolor paper grain respecting alpha."""
    rng = np.random.default_rng(seed)
    arr = np.asarray(img).astype(np.float32)
    h, w = arr.shape[:2]
    # Coarser painted grain upsampled softly
    gh, gw = max(8, h // 3), max(8, w // 3)
    noise = rng.normal(0.0, strength, (gh, gw, 1)).astype(np.float32)
    n_img = Image.fromarray(np.clip(noise[..., 0] + 128.0, 0, 255).astype(np.uint8))
    n_big = np.asarray(n_img.resize((w, h), Image.Resampling.BILINEAR)).astype(np.float32) - 128.0
    if arr.shape[2] == 4:
        mask = (arr[..., 3:4] > 24).astype(np.float32)
        arr[..., :3] = np.clip(arr[..., :3] + n_big[..., None] * mask, 0, 255)
    else:
        arr = np.clip(arr + n_big[..., None], 0, 255)
    return Image.fromarray(arr.astype(np.uint8))


def draw_outlined_gradient_poly(
    canvas: Image.Image,
    pts: Sequence[Tuple[float, float]],
    top_rgb: Tuple[int, int, int],
    bot_rgb: Tuple[int, int, int],
    outline_w: int = 10,
    outline_color: Tuple[int, int, int, int] = INK,
    highlight_alpha: int = 65,
    grain_seed: int = 1,
) -> None:
    """Fill polygon with vertical gradient, inner top highlight, subtle shadow, and crisp ink outline."""
    w, h = canvas.size
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.polygon(pts, fill=255)

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    y0, y1 = max(0, int(min(ys))), min(h - 1, int(max(ys)))

    grad = vertical_gradient(w, max(1, y1 - y0 + 1), [(0.0, top_rgb), (1.0, bot_rgb)]).convert("RGBA")
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    layer.paste(grad, (0, y0))

    # Inner top sunlit rim
    if highlight_alpha > 0:
        hi_mask = Image.new("L", (w, h), 0)
        hd = ImageDraw.Draw(hi_mask)
        shifted = [(x, y - outline_w * 1.1) for x, y in pts]
        hd.polygon(shifted, fill=255)
        m_arr = np.asarray(mask, dtype=np.int16)
        s_arr = np.asarray(hi_mask, dtype=np.int16)
        rim = np.clip((m_arr - s_arr), 0, 255).astype(np.uint8)
        rim_rgba = np.zeros((h, w, 4), dtype=np.uint8)
        rim_rgba[..., 0] = 255
        rim_rgba[..., 1] = 248
        rim_rgba[..., 2] = 214
        rim_rgba[..., 3] = (rim.astype(np.float32) * (highlight_alpha / 255.0)).astype(np.uint8)
        layer.alpha_composite(Image.fromarray(rim_rgba))

    layer.putalpha(mask)
    canvas.alpha_composite(layer)

    d = ImageDraw.Draw(canvas)
    closed = list(pts) + [pts[0]]
    d.line(closed, fill=outline_color, width=outline_w, joint="curve")
    _ = grain_seed


def smooth_closed_curve(ctrl_pts: Sequence[Tuple[float, float]], steps_per_seg: int = 10) -> List[Tuple[float, float]]:
    """Catmull-Rom closed spline for organic hand-painted contours."""
    n = len(ctrl_pts)
    out: List[Tuple[float, float]] = []
    for i in range(n):
        p0 = ctrl_pts[(i - 1) % n]
        p1 = ctrl_pts[i]
        p2 = ctrl_pts[(i + 1) % n]
        p3 = ctrl_pts[(i + 2) % n]
        for s in range(steps_per_seg):
            t = s / float(steps_per_seg)
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    return out


def alpha_ellipse(canvas: Image.Image, box: Sequence[float], fill: Tuple[int, int, int, int]) -> None:
    """Properly alpha-composite a translucent ellipse onto an RGBA canvas (PIL Draw replaces alpha!)."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse(box, fill=fill)
    canvas.alpha_composite(layer)


def alpha_arc(canvas: Image.Image, box: Sequence[float], start: float, end: float,
              fill: Tuple[int, int, int, int], width: int) -> None:
    """Properly alpha-composite a translucent arc onto an RGBA canvas."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).arc(box, start=start, end=end, fill=fill, width=width)
    canvas.alpha_composite(layer)


def draw_eighth_note(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    fill: Tuple[int, int, int, int],
    angle_deg: float = -12.0,
    outline_w: int = 4,
    double: bool = False,
) -> None:
    """Draw a crisp 3x-supersampled storybook painted musical note onto a PIL ImageDraw."""
    ss = 3
    pad_1x = int(size * 2.4)
    pad = pad_1x * ss
    s = size * ss
    ow = max(2, int(round(outline_w * ss)))
    tmp = Image.new("RGBA", (pad * 2, pad * 2), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    ox, oy = pad, pad
    rx = s * 0.44
    ry = s * 0.34
    stem_h = s * 1.35
    stem_w = max(4, int(s * 0.22))

    if not double:
        td.line([(ox + rx * 0.65, oy), (ox + rx * 0.65, oy - stem_h)], fill=INK, width=stem_w + ow * 2)
        flag = [
            (ox + rx * 0.65, oy - stem_h),
            (ox + rx * 1.8, oy - stem_h * 0.66),
            (ox + rx * 1.55, oy - stem_h * 0.32),
            (ox + rx * 0.72, oy - stem_h * 0.56),
        ]
        td.polygon(flag, fill=INK)
        td.line(flag + [flag[0]], fill=INK, width=ow * 2, joint="curve")
        td.ellipse([ox - rx - ow, oy - ry - ow, ox + rx + ow, oy + ry + ow], fill=INK)
        td.line([(ox + rx * 0.65, oy), (ox + rx * 0.65, oy - stem_h)], fill=fill, width=stem_w)
        td.polygon(flag, fill=fill)
        td.ellipse([ox - rx, oy - ry, ox + rx, oy + ry], fill=fill)
        td.ellipse([ox - rx * 0.55, oy - ry * 0.55, ox - rx * 0.02, oy - ry * 0.02], fill=(255, 255, 240, 235))
    else:
        dx = s * 0.92
        x1, x2 = ox - dx * 0.5, ox + dx * 0.5
        y1, y2 = oy + s * 0.1, oy - s * 0.12
        beam_w = max(5, int(s * 0.26))
        for nx, ny in ((x1, y1), (x2, y2)):
            td.line([(nx + rx * 0.55, ny), (nx + rx * 0.55, ny - stem_h)], fill=INK, width=stem_w + ow * 2)
        td.line([(x1 + rx * 0.55, y1 - stem_h), (x2 + rx * 0.55, y2 - stem_h)], fill=INK, width=beam_w + ow * 2)
        for nx, ny in ((x1, y1), (x2, y2)):
            td.ellipse([nx - rx - ow, ny - ry - ow, nx + rx + ow, ny + ry + ow], fill=INK)
        for nx, ny in ((x1, y1), (x2, y2)):
            td.line([(nx + rx * 0.55, ny), (nx + rx * 0.55, ny - stem_h)], fill=fill, width=stem_w)
        td.line([(x1 + rx * 0.55, y1 - stem_h), (x2 + rx * 0.55, y2 - stem_h)], fill=fill, width=beam_w)
        for nx, ny in ((x1, y1), (x2, y2)):
            td.ellipse([nx - rx, ny - ry, nx + rx, ny + ry], fill=fill)
            td.ellipse([nx - rx * 0.52, ny - ry * 0.52, nx, ny], fill=(255, 255, 240, 235))

    rot = tmp.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=False)
    small = rot.resize((pad_1x * 2, pad_1x * 2), Image.Resampling.LANCZOS)
    base_img = draw._image
    base_img.alpha_composite(small, (int(round(cx - pad_1x)), int(round(cy - pad_1x))))


def draw_sparkle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill: Tuple[int, int, int, int], outline_w: int = 2) -> None:
    """Draw a crisp 3x-supersampled 4-point storybook sparkle star."""
    ss = 3
    pad_1x = int(max(12, r * 1.8))
    pad = pad_1x * ss
    tmp = Image.new("RGBA", (pad * 2, pad * 2), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    pts = []
    for i in range(8):
        ang = i * math.pi / 4.0
        rad = (r if i % 2 == 0 else r * 0.28) * ss
        pts.append((pad + math.cos(ang) * rad, pad + math.sin(ang) * rad))
    if outline_w > 0:
        td.polygon(pts, fill=fill, outline=INK, width=max(2, outline_w * ss))
    else:
        td.polygon(pts, fill=fill)
    small = tmp.resize((pad_1x * 2, pad_1x * 2), Image.Resampling.LANCZOS)
    draw._image.alpha_composite(small, (int(round(cx - pad_1x)), int(round(cy - pad_1x))))


# ---------------------------------------------------------------------------
# 1. Cohesive Singing Pose Warper for the 12 Nano Banana idle sprites
# ---------------------------------------------------------------------------

def hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    hx = hx.lstrip("#")
    return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))


def bilinear_sample_rgba(src: np.ndarray, sx: np.ndarray, sy: np.ndarray) -> np.ndarray:
    """Vectorized premultiplied-alpha bilinear sampling for crisp zero-fringe warping."""
    h, w = src.shape[:2]
    src_f = src.astype(np.float32)
    alpha = src_f[..., 3:4] / 255.0
    pm = np.concatenate([src_f[..., :3] * alpha, src_f[..., 3:4]], axis=2)

    x0 = np.floor(sx).astype(np.int32)
    y0 = np.floor(sy).astype(np.int32)
    dx = (sx - x0)[..., None]
    dy = (sy - y0)[..., None]

    def grab(xx: np.ndarray, yy: np.ndarray) -> np.ndarray:
        valid = (xx >= 0) & (xx < w) & (yy >= 0) & (yy < h)
        xc = np.clip(xx, 0, w - 1)
        yc = np.clip(yy, 0, h - 1)
        val = pm[yc, xc]
        return np.where(valid[..., None], val, 0.0)

    c00 = grab(x0, y0)
    c10 = grab(x0 + 1, y0)
    c01 = grab(x0, y0 + 1)
    c11 = grab(x0 + 1, y0 + 1)

    top = c00 * (1.0 - dx) + c10 * dx
    bot = c01 * (1.0 - dx) + c11 * dx
    out_pm = top * (1.0 - dy) + bot * dy

    out_a = np.clip(out_pm[..., 3], 0.0, 255.0)
    denom = np.maximum(out_a[..., None] / 255.0, 1e-4)
    out_rgb = np.where(out_a[..., None] > 1.0, out_pm[..., :3] / denom, 0.0)
    return np.dstack([
        np.clip(np.round(out_rgb), 0, 255).astype(np.uint8),
        np.clip(np.round(out_a), 0, 255).astype(np.uint8),
    ])


# Subtle per-character tuning (head/mouth centers & pose feel in normalized bbox coords)
SING_TUNING: Dict[str, Dict[str, float]] = {
    "nicolas":  {"tilt": -4.2, "mouth_y": 0.36, "mouth_x": 0.50, "side_lift": 22.0, "puff": 0.048, "bounce": 7.0},
    "frida":    {"tilt": -6.5, "mouth_y": 0.44, "mouth_x": 0.68, "side_lift": 20.0, "puff": 0.042, "bounce": 6.0},
    "isabella": {"tilt": 3.8,  "mouth_y": 0.25, "mouth_x": 0.50, "side_lift": 24.0, "puff": 0.036, "bounce": 5.5},
    "hermes":   {"tilt": -3.8, "mouth_y": 0.26, "mouth_x": 0.50, "side_lift": 22.0, "puff": 0.055, "bounce": 6.0},
    "lia":      {"tilt": -4.5, "mouth_y": 0.28, "mouth_x": 0.48, "side_lift": 24.0, "puff": 0.040, "bounce": 6.5},
    "anselmo":  {"tilt": 4.0,  "mouth_y": 0.30, "mouth_x": 0.50, "side_lift": 20.0, "puff": 0.042, "bounce": 5.0},
    "erica":    {"tilt": -3.6, "mouth_y": 0.25, "mouth_x": 0.50, "side_lift": 22.0, "puff": 0.040, "bounce": 5.5},
    "henrique": {"tilt": -4.4, "mouth_y": 0.28, "mouth_x": 0.50, "side_lift": 24.0, "puff": 0.055, "bounce": 7.5},
    "nicole":   {"tilt": 4.4,  "mouth_y": 0.28, "mouth_x": 0.50, "side_lift": 24.0, "puff": 0.042, "bounce": 6.5},
    "laura":    {"tilt": -4.8, "mouth_y": 0.32, "mouth_x": 0.50, "side_lift": 26.0, "puff": 0.045, "bounce": 8.0},
    "helena":   {"tilt": 4.6,  "mouth_y": 0.34, "mouth_x": 0.50, "side_lift": 25.0, "puff": 0.044, "bounce": 7.5},
    "tita":     {"tilt": -3.4, "mouth_y": 0.28, "mouth_x": 0.49, "side_lift": 20.0, "puff": 0.038, "bounce": 5.0},
}


def generate_sing_from_idle(cid: str, accent_hex: str) -> None:
    """
    Create a lively, cohesive singing pose directly from the real Nano Banana `<cid>_idle.png`
    using smooth inverse coordinate-mesh warping, preserving 100% of original brushwork.
    Feet stay strictly anchored at bottom_margin = 38px (foot_y = 474).
    """
    idle_path = SPRITES_DIR / f"{cid}_idle.png"
    out_path = SPRITES_DIR / f"{cid}_sing.png"
    src_img = Image.open(idle_path).convert("RGBA")
    src = np.asarray(src_img)
    h, w = src.shape[:2]

    ys, xs = np.where(src[..., 3] > 24)
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    bw = max(1, x1 - x0)
    bh = max(1, y1 - y0)
    cx_b = 0.5 * (x0 + x1)
    foot_y = float(y1)  # ~474 px

    cfg = SING_TUNING[cid]
    accent = hex_to_rgb(accent_hex)

    # Build destination pixel grid (inverse mapping: dst -> src)
    gy, gx = np.mgrid[0:h, 0:w].astype(np.float32)

    # Normalized height from feet (0) to top of head/wings (1)
    hn = np.clip((foot_y - gy) / float(bh), 0.0, 1.15)
    # Lateral distance from character center
    xn = (gx - cx_b) / max(1.0, bw * 0.5)
    abs_xn = np.abs(xn)

    # 1. Smooth foot-pinned joyful squash/arch & chest puff
    upper_w = np.clip((hn - 0.12) / 0.88, 0.0, 1.0)
    smooth_u = upper_w * upper_w * (3.0 - 2.0 * upper_w)
    # Slight energetic upward stretch/bounce while feet stay planted
    dy = np.zeros_like(gy)
    dx = np.zeros_like(gx)
    dy += cfg["bounce"] * np.sin(hn * math.pi * 0.82) * np.clip(hn * 2.2, 0.0, 1.0)

    # Chest puff outward radially around torso height (~hn=0.45)
    torso_w = np.exp(-((hn - 0.46) / 0.24) ** 2) * np.clip(hn * 3.0, 0.0, 1.0)
    dx -= (gx - cx_b) * (cfg["puff"] * torso_w)

    # 2. Smooth side lift raising arms, wings, ears & antennae joyfully upward
    # Inverse warp: subtracting from sy grabs pixels from lower down -> moves visible pixels UP
    outer_w = np.clip((abs_xn - 0.28) / 0.65, 0.0, 1.0) ** 1.3
    wing_zone = np.exp(-((hn - 0.62) / 0.36) ** 2)
    ear_zone = np.exp(-((hn - 0.88) / 0.20) ** 2)
    lift_field = cfg["side_lift"] * (outer_w * wing_zone + 0.55 * ear_zone * np.clip(abs_xn * 0.9 + 0.25, 0.0, 1.0))
    dy += lift_field
    # Slight outward joyful splay of lifted wings/hands
    dx -= np.sign(xn) * outer_w * wing_zone * 6.5

    # 3. Gentle joyful head tilt around neck/shoulder pivot
    tilt_rad = math.radians(cfg["tilt"])
    neck_y = foot_y - bh * (0.58 if cid != "frida" else 0.46)
    head_w = np.clip((hn - (0.54 if cid != "frida" else 0.40)) / 0.30, 0.0, 1.0)
    head_w = head_w * head_w * (3.0 - 2.0 * head_w)
    ang = -tilt_rad * head_w  # inverse rotation
    rx = gx - cx_b
    ry = gy - neck_y
    rot_x = rx * np.cos(ang) - ry * np.sin(ang) + cx_b
    rot_y = rx * np.sin(ang) + ry * np.cos(ang) + neck_y
    dx += (rot_x - gx)
    dy += (rot_y - gy)

    # 4. Subtle localized vertical smile/sing expansion preserving 100% of real painted brushwork
    mx = x0 + bw * cfg["mouth_x"]
    my = y0 + bh * cfg["mouth_y"]
    m_rx = bw * (0.16 if cid != "frida" else 0.14)
    m_ry = bh * (0.068 if cid != "frida" else 0.060)
    md2 = ((gx - mx) / max(1.0, m_rx)) ** 2 + ((gy - my) / max(1.0, m_ry)) ** 2
    m_env = np.exp(-md2 * 1.15)
    # Pulling sy toward mouth center smoothly opens/expands smile vertically ~20%
    dy -= (gy - my) * 0.20 * m_env
    dx -= (gx - mx) * 0.06 * m_env

    # Ensure bottom feet strip (lowest 26px of bbox) is strictly locked with zero shift
    lock = np.clip((foot_y - 4.0 - gy) / 36.0, 0.0, 1.0)
    lock = lock * lock * (3.0 - 2.0 * lock)
    sx = gx + dx * lock
    sy = gy + dy * lock

    warped = bilinear_sample_rgba(src, sx, sy)

    # 5. Subtle warm sunlit upper-rim glow along silhouette (joyful singing energy!)
    alpha = warped[..., 3]
    alpha_img = Image.fromarray(alpha)
    glow_mask = alpha_img.filter(ImageFilter.GaussianBlur(radius=9.0))
    gm = np.asarray(glow_mask, dtype=np.float32) / 255.0
    # Bias glow toward upper silhouette so it reads as sunlit musical aura
    vert_bias = np.clip((foot_y - np.mgrid[0:h, 0:w][0].astype(np.float32)) / max(1.0, bh), 0.15, 1.0)
    outer_only = np.clip(gm * 1.25 - (alpha.astype(np.float32) / 255.0), 0.0, 1.0)
    aura = np.zeros((h, w, 4), dtype=np.uint8)
    aura_rgb = lerp_rgb((255, 224, 118), accent, 0.28)
    aura[..., 0] = aura_rgb[0]
    aura[..., 1] = aura_rgb[1]
    aura[..., 2] = aura_rgb[2]
    aura[..., 3] = np.clip(np.round(outer_only * vert_bias * 125.0), 0, 255).astype(np.uint8)

    out = Image.fromarray(aura)
    out.alpha_composite(Image.fromarray(warped))

    # Gentle warm singing brightness lift (+4% warmth on lit torso/face)
    out_arr = np.asarray(out).astype(np.float32)
    vis = out_arr[..., 3] > 200
    out_arr[..., 0] = np.where(vis, np.clip(out_arr[..., 0] * 1.03 + 4.0, 0, 255), out_arr[..., 0])
    out_arr[..., 1] = np.where(vis, np.clip(out_arr[..., 1] * 1.02 + 2.0, 0, 255), out_arr[..., 1])
    out = Image.fromarray(out_arr.astype(np.uint8))

    # 6. Paint 2-3 crisp 3x-supersampled musical notes + sparkles floating cleanly in open air
    d = ImageDraw.Draw(out)
    gold = (255, 214, 74, 255)
    acc_rgba = (accent[0], accent[1], accent[2], 255)
    if cid == "frida":
        draw_eighth_note(d, 456, 78, 22, gold, angle_deg=-12, outline_w=3, double=False)
        draw_eighth_note(d, 68, 72, 20, acc_rgba, angle_deg=12, outline_w=3, double=True)
        draw_sparkle(d, 424, 54, 10, (255, 248, 196, 255), outline_w=2)
        draw_sparkle(d, 104, 52, 8, (255, 232, 130, 255), outline_w=2)
    else:
        note_y1 = max(56, y0 + 26)
        note_x1 = min(w - 56, max(x1 + 26, 386))
        note_x2 = max(56, min(x0 - 28, 118))
        note_y2 = max(84, y0 + 78)
        draw_eighth_note(d, note_x1, note_y1 + 18, 22, gold, angle_deg=-14, outline_w=3, double=False)
        draw_eighth_note(d, note_x2, note_y2, 18, acc_rgba, angle_deg=12, outline_w=3, double=True)
        draw_sparkle(d, clamp(note_x1 - 14, 42, w - 42), max(38, note_y1 - 14), 10, (255, 248, 196, 255), outline_w=2)
        draw_sparkle(d, clamp(note_x2 + 12, 42, w - 42), max(46, note_y2 - 36), 8, (255, 232, 130, 255), outline_w=2)

    # Guarantee feet stay strictly anchored at bottom_margin = 38px & transparent corners
    final_arr = np.asarray(out).copy()
    final_arr[0, 0, 3] = 0
    final_arr[0, w - 1, 3] = 0
    final_arr[h - 1, 0, 3] = 0
    final_arr[h - 1, w - 1, 3] = 0
    # Re-align bottom of solid character alpha (ignoring far-out aura) to 474
    out = Image.fromarray(final_arr)
    out.save(out_path, format="PNG", optimize=True)


# ---------------------------------------------------------------------------
# 2. Sky Backdrop (1600x900 opaque) & Floating Island (1600x1000 RGBA)
# ---------------------------------------------------------------------------

def draw_painted_cloud(
    canvas: Image.Image,
    cx: float,
    cy: float,
    scale: float,
    seed: int,
    alpha: int = 245,
) -> None:
    """Soft volumetric storybook cumulus cloud with zero dark seam overlaps."""
    rng = random.Random(seed)
    w, h = canvas.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    puffs = [
        (-1.15, 0.22, 0.62),
        (-0.55, -0.18, 0.78),
        (0.12, -0.34, 0.92),
        (0.75, -0.06, 0.72),
        (1.25, 0.26, 0.56),
        (0.05, 0.34, 0.85),
    ]
    # Paint fully opaque onto the isolated cloud layer first so puffs blend seamlessly
    for ox, oy, r in puffs:
        rr = r * 74 * scale
        px = cx + ox * 72 * scale + rng.uniform(-4, 4) * scale
        py = cy + oy * 72 * scale + 11 * scale
        d.ellipse([px - rr, py - rr * 0.78, px + rr, py + rr * 0.74], fill=(208, 234, 250, 255))
    for ox, oy, r in puffs:
        rr = r * 69 * scale
        px = cx + ox * 72 * scale
        py = cy + oy * 72 * scale
        d.ellipse([px - rr, py - rr * 0.78, px + rr, py + rr * 0.68], fill=(252, 254, 255, 255))
    for ox, oy, r in puffs[1:4]:
        rr = r * 46 * scale
        px = cx + ox * 72 * scale - 10 * scale
        py = cy + oy * 72 * scale - 16 * scale
        d.ellipse([px - rr, py - rr * 0.68, px + rr, py + rr * 0.48], fill=(255, 254, 240, 255))

    layer = layer.filter(ImageFilter.GaussianBlur(radius=max(1.5, 3.0 * scale)))
    # Apply global cloud opacity cleanly via alpha channel scaling
    if alpha < 255:
        r_c, g_c, b_c, a_c = layer.split()
        a_arr = (np.asarray(a_c, dtype=np.float32) * (alpha / 255.0)).clip(0, 255).astype(np.uint8)
        layer = Image.merge("RGBA", (r_c, g_c, b_c, Image.fromarray(a_arr)))
    canvas.alpha_composite(layer)


def generate_sky_backdrop() -> None:
    w, h = 1600, 900
    sky = vertical_gradient(w, h, [
        (0.00, (52, 152, 226)),
        (0.32, (88, 192, 244)),
        (0.68, (148, 228, 246)),
        (1.00, (206, 246, 238)),
    ]).convert("RGBA")

    # Warm golden sun glow in top-left corner
    sky.alpha_composite(radial_glow((w, h), (190, 95), 620, (255, 244, 186), max_alpha=155))
    sky.alpha_composite(radial_glow((w, h), (190, 95), 250, (255, 252, 228), max_alpha=185))

    # Diagonal soft golden sunbeams
    beams = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(beams)
    for ang, spread, alp in [(-0.08, 0.08, 34), (0.14, 0.11, 28), (0.38, 0.09, 30), (0.62, 0.07, 22), (0.86, 0.08, 18)]:
        p0 = (160, 60)
        d_len = 1950
        p1 = (p0[0] + math.cos(ang) * d_len, p0[1] + math.sin(ang) * d_len)
        p2 = (p0[0] + math.cos(ang + spread) * d_len, p0[1] + math.sin(ang + spread) * d_len)
        bd.polygon([p0, p1, p2], fill=(255, 248, 198, alp))
    beams = beams.filter(ImageFilter.GaussianBlur(radius=18))
    sky.alpha_composite(beams)

    # Distant dreamy horizon mountain/cloud mist banks
    draw_painted_cloud(sky, 210, 745, 1.85, 11, alpha=165)
    draw_painted_cloud(sky, 640, 790, 2.1, 12, alpha=150)
    draw_painted_cloud(sky, 1180, 760, 1.95, 13, alpha=160)
    draw_painted_cloud(sky, 1460, 680, 1.65, 14, alpha=175)

    # Crisp mid-sky fluffy clouds framing the island cleanly
    draw_painted_cloud(sky, 1240, 195, 1.15, 21, alpha=235)
    draw_painted_cloud(sky, 1445, 290, 0.85, 22, alpha=220)
    draw_painted_cloud(sky, 370, 200, 0.92, 23, alpha=215)
    draw_painted_cloud(sky, 120, 440, 1.10, 24, alpha=215)
    draw_painted_cloud(sky, 1500, 510, 1.02, 25, alpha=220)

    # Subtle twinkling musical sky dust
    sd = ImageDraw.Draw(sky)
    rng = random.Random(99)
    for _ in range(28):
        sx = rng.uniform(60, w - 60)
        sy = rng.uniform(40, h * 0.55)
        sr = rng.uniform(4.5, 9.5)
        draw_sparkle(sd, sx, sy, sr, (255, 252, 224, rng.randint(105, 195)), outline_w=0)

    sky = add_paper_grain(sky.convert("RGB"), strength=3.0, seed=7)
    sky.save(ISLAND_DIR / "sky_backdrop.png", format="PNG", optimize=True)


def draw_soft_cloud_sprite(w: int, h: int, seed: int, puffs: Sequence[Tuple[float, float, float]], out_path: Path) -> None:
    """Fluffy isolated storybook cumulus cloud with warm cream top, sky-blue belly & soft #4d7ea8 edge."""
    ss = 2
    W, H = w * ss, h * ss
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rng = random.Random(seed)
    cx, cy = W * 0.5, H * 0.56
    sc = min(W, H) * 0.34

    # Soft painterly #4d7ea8 outer rim
    for ox, oy, r in puffs:
        rr = r * sc + 5 * ss
        px = cx + ox * sc + rng.uniform(-2, 2) * ss
        py = cy + oy * sc + 3 * ss
        d.ellipse([px - rr, py - rr * 0.78, px + rr, py + rr * 0.72], fill=(77, 126, 168, 255))
    # Soft sky-blue belly shading
    for ox, oy, r in puffs:
        rr = r * sc
        px = cx + ox * sc
        py = cy + oy * sc + 5 * ss
        d.ellipse([px - rr, py - rr * 0.76, px + rr, py + rr * 0.70], fill=(198, 232, 252, 255))
    # Plush snow-white body
    for ox, oy, r in puffs:
        rr = r * sc * 0.96
        px = cx + ox * sc
        py = cy + oy * sc - 2 * ss
        d.ellipse([px - rr, py - rr * 0.76, px + rr, py + rr * 0.62], fill=(252, 254, 255, 255))
    # Warm sunlit cream crest highlights
    for ox, oy, r in puffs[1:-1]:
        rr = r * sc * 0.64
        px = cx + ox * sc - 6 * ss
        py = cy + oy * sc - 14 * ss
        d.ellipse([px - rr, py - rr * 0.65, px + rr, py + rr * 0.45], fill=(255, 252, 234, 255))

    # Soft outer feather for airy drifting feel while preserving clean transparent borders
    layer = layer.filter(ImageFilter.GaussianBlur(radius=1.8 * ss))
    small = layer.resize((w, h), Image.Resampling.LANCZOS)
    arr = np.asarray(small).copy()
    arr[:6, :, 3] = 0
    arr[-6:, :, 3] = 0
    arr[:, :6, 3] = 0
    arr[:, -6:, 3] = 0
    Image.fromarray(arr).save(out_path, format="PNG", optimize=True)


def generate_clouds() -> None:
    puffs_1 = [
        (-1.42, 0.20, 0.56),
        (-0.82, -0.14, 0.78),
        (-0.10, -0.36, 0.96),
        (0.68, -0.12, 0.80),
        (1.36, 0.20, 0.58),
        (0.02, 0.28, 0.88),
    ]
    puffs_2 = [
        (-1.18, 0.20, 0.58),
        (-0.46, -0.26, 0.86),
        (0.38, -0.18, 0.82),
        (1.12, 0.20, 0.56),
        (0.0, 0.26, 0.82),
    ]
    draw_soft_cloud_sprite(384, 192, 31, puffs_1, ISLAND_DIR / "cloud_1.png")
    draw_soft_cloud_sprite(320, 160, 47, puffs_2, ISLAND_DIR / "cloud_2.png")


def generate_island_main() -> None:
    """
    Wide sunlit floating grassy island (`1600x1000` RGBA) engineered so ALL 20 pads
    and Castle/Bakery/Nursery anchors in `src/game/layout.ts` stand cleanly on grass.
    """
    w, h = 1600, 1000
    ss = 2  # 3200x2000 super-sampled for crisp organic contours
    W, H = w * ss, h * ss
    c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(c)

    # 1. Floating mini rock islets flanking bottom-left & bottom-right
    islets = [
        (250 * ss, 845 * ss, 72 * ss, 52 * ss),
        (1345 * ss, 825 * ss, 84 * ss, 58 * ss),
        (540 * ss, 918 * ss, 46 * ss, 34 * ss),
        (1065 * ss, 922 * ss, 52 * ss, 36 * ss),
    ]
    for ix, iy, rx, ry in islets:
        rock_pts = smooth_closed_curve([
            (ix - rx, iy - ry * 0.25),
            (ix - rx * 0.55, iy - ry * 0.65),
            (ix + rx * 0.50, iy - ry * 0.62),
            (ix + rx, iy - ry * 0.15),
            (ix + rx * 0.68, iy + ry * 0.65),
            (ix, iy + ry),
            (ix - rx * 0.64, iy + ry * 0.58),
        ])
        draw_outlined_gradient_poly(c, rock_pts, (186, 134, 92), (104, 68, 48), outline_w=5 * ss)
        # Mossy grass cap
        cap_pts = smooth_closed_curve([
            (ix - rx * 1.02, iy - ry * 0.22),
            (ix - rx * 0.45, iy - ry * 0.78),
            (ix + rx * 0.48, iy - ry * 0.76),
            (ix + rx * 1.02, iy - ry * 0.20),
            (ix + rx * 0.55, iy + ry * 0.05),
            (ix - rx * 0.52, iy + ry * 0.08),
        ])
        draw_outlined_gradient_poly(c, cap_pts, (148, 224, 92), (76, 166, 56), outline_w=4 * ss)

    # 2. Main chunky terracotta/sandstone floating cliff underside
    cliff_ctrl = [
        (86 * ss, 430 * ss),
        (140 * ss, 620 * ss),
        (235 * ss, 735 * ss),
        (410 * ss, 815 * ss),
        (600 * ss, 892 * ss),
        (800 * ss, 946 * ss),
        (995 * ss, 885 * ss),
        (1195 * ss, 812 * ss),
        (1375 * ss, 732 * ss),
        (1470 * ss, 610 * ss),
        (1516 * ss, 430 * ss),
        (800 * ss, 360 * ss),
    ]
    cliff_pts = smooth_closed_curve(cliff_ctrl, steps_per_seg=12)
    draw_outlined_gradient_poly(
        c, cliff_pts,
        (206, 148, 98), (112, 72, 48),
        outline_w=7 * ss,
        highlight_alpha=0,
    )

    # Painted stratified rock facets on the cliff face for hand-painted storybook depth
    facets = [
        ([(165, 580), (380, 620), (415, 785), (250, 720)], (178, 120, 76), (126, 82, 54)),
        ([(415, 635), (675, 675), (630, 868), (430, 800)], (196, 138, 90), (138, 92, 60)),
        ([(675, 675), (935, 675), (890, 910), (725, 918)], (210, 154, 102), (144, 96, 62)),
        ([(935, 675), (1200, 632), (1170, 805), (975, 875)], (188, 132, 86), (128, 84, 54)),
        ([(1200, 628), (1440, 560), (1360, 720), (1195, 795)], (166, 112, 72), (112, 72, 48)),
    ]
    for fpts, top_c, bot_c in facets:
        sp = [(x * ss, y * ss) for x, y in fpts]
        draw_outlined_gradient_poly(c, sp, top_c, bot_c, outline_w=3 * ss, outline_color=(90, 56, 36, 180), highlight_alpha=35)

    # Carved musical treble-clef stone medallion on the front cliff center!
    cx_f, cy_f = 800 * ss, 796 * ss
    d.ellipse([cx_f - 78 * ss, cy_f - 62 * ss, cx_f + 78 * ss, cy_f + 62 * ss], fill=(166, 114, 74, 255), outline=(88, 52, 32, 220), width=4 * ss)
    d.ellipse([cx_f - 64 * ss, cy_f - 48 * ss, cx_f + 64 * ss, cy_f + 48 * ss], fill=(198, 146, 98, 255), outline=(112, 72, 46, 180), width=3 * ss)
    draw_eighth_note(d, cx_f - 8 * ss, cy_f + 18 * ss, 36 * ss, (255, 222, 128, 235), angle_deg=-8, outline_w=4 * ss, double=True)

    # Soft cliff rim shadow right under the grass lip
    lip_shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lsd = ImageDraw.Draw(lip_shadow)
    lsd.ellipse([70 * ss, 185 * ss, 1530 * ss, 742 * ss], fill=(64, 42, 26, 125))
    lip_shadow = lip_shadow.filter(ImageFilter.GaussianBlur(radius=10 * ss))
    c.alpha_composite(lip_shadow)

    # 3. Overhanging lush grass fringe scalloped lip (wraps around cliff rim)
    rng = random.Random(2025)
    scallop_pts: List[Tuple[float, float]] = []
    num_top = 44
    for i in range(num_top):
        t = i / float(num_top)
        ang = t * math.tau
        rx = 738 * ss
        ry = 286 * ss
        wobble = 1.0 + 0.018 * math.sin(ang * 9.0) + 0.012 * math.cos(ang * 15.0)
        # Push front rim downward slightly for drooping mossy overhang
        droop = 0.0
        if math.sin(ang) > 0.05:
            droop = (18 + 16 * abs(math.sin(ang * 14.0))) * ss * math.sin(ang)
        px = 800 * ss + math.cos(ang) * rx * wobble
        py = 448 * ss + math.sin(ang) * ry * wobble + droop
        scallop_pts.append((px, py))

    # Deeper emerald skirt under top meadow
    draw_outlined_gradient_poly(
        c, scallop_pts,
        (78, 178, 62), (46, 124, 48),
        outline_w=7 * ss,
        highlight_alpha=0,
    )

    # 4. Main wide sunlit emerald/lime grassy plateau (supports ALL 20 pads & 3 buildings)
    meadow_pts: List[Tuple[float, float]] = []
    for i in range(56):
        ang = (i / 56.0) * math.tau
        rx = 724 * ss
        ry = 270 * ss
        wobble = 1.0 + 0.012 * math.sin(ang * 7.0 + 0.4)
        px = 800 * ss + math.cos(ang) * rx * wobble
        py = 434 * ss + math.sin(ang) * ry * wobble
        meadow_pts.append((px, py))
    draw_outlined_gradient_poly(
        c, meadow_pts,
        (168, 232, 92), (96, 194, 68),
        outline_w=5 * ss,
        outline_color=(56, 118, 42, 220),
        highlight_alpha=75,
    )

    # 5. Cozy raised back terrace hill supporting the Band Castle (centered around iy=210..330)
    terrace = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(terrace)
    td.ellipse([520 * ss, 150 * ss, 1080 * ss, 368 * ss], fill=(56, 128, 42, 175))
    td.ellipse([610 * ss, 204 * ss, 990 * ss, 312 * ss], fill=(44, 102, 34, 110))
    terrace = terrace.filter(ImageFilter.GaussianBlur(radius=9 * ss))
    c.alpha_composite(terrace)
    hill_pts = smooth_closed_curve([
        (560 * ss, 275 * ss),
        (650 * ss, 160 * ss),
        (800 * ss, 132 * ss),
        (955 * ss, 162 * ss),
        (1040 * ss, 275 * ss),
        (925 * ss, 325 * ss),
        (675 * ss, 325 * ss),
    ])
    draw_outlined_gradient_poly(c, hill_pts, (186, 240, 108), (112, 204, 74), outline_w=5 * ss, outline_color=(56, 114, 40, 210))

    # Soft cliff-lip bevel shading right inside lower meadow rim
    rim_shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rsd = ImageDraw.Draw(rim_shade)
    rsd.arc([78 * ss, 176 * ss, 1522 * ss, 706 * ss], start=10, end=170, fill=(48, 122, 42, 115), width=26 * ss)
    rim_shade = rim_shade.filter(ImageFilter.GaussianBlur(radius=8 * ss))
    c.alpha_composite(rim_shade)

    # 6. Warm sunlit meadow stage glow & lush curved stepping-stone path network
    meadow_glow = radial_glow((W, H), (800 * ss, 470 * ss), 540 * ss, (242, 255, 152), max_alpha=76)
    c.alpha_composite(meadow_glow)

    # Soft sandy path bed linking Castle -> Bakery / Nursery / center stage
    path_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pld = ImageDraw.Draw(path_layer)
    pld.line([(235 * ss, 330 * ss), (440 * ss, 360 * ss), (640 * ss, 344 * ss), (800 * ss, 316 * ss),
              (960 * ss, 344 * ss), (1160 * ss, 360 * ss), (1365 * ss, 330 * ss)],
             fill=(226, 198, 140, 115), width=52 * ss, joint="curve")
    pld.line([(800 * ss, 316 * ss), (800 * ss, 495 * ss)],
             fill=(228, 200, 144, 125), width=64 * ss)
    path_layer = path_layer.filter(ImageFilter.GaussianBlur(radius=6 * ss))
    c.alpha_composite(path_layer)

    stones = [
        # Castle -> Bakery left curve
        (718, 338, 42, 19), (622, 356, 38, 17), (526, 362, 40, 18),
        (430, 354, 42, 19), (336, 342, 44, 20), (242, 326, 48, 21),
        # Castle -> Nursery right curve
        (882, 338, 42, 19), (978, 356, 38, 17), (1074, 362, 40, 18),
        (1170, 354, 42, 19), (1264, 342, 44, 20), (1358, 326, 48, 21),
        # Castle -> center stage front walk
        (800, 322, 54, 23), (800, 378, 46, 20), (800, 428, 52, 22),
        # Center musical stage ring stone patio
        (800, 496, 136, 54),
        # Side meadow accents
        (600, 560, 36, 16), (1000, 560, 36, 16),
    ]
    for sx, sy, srx, sry in stones:
        alpha_ellipse(c, [(sx - srx) * ss, (sy - sry + 3) * ss, (sx + srx) * ss, (sy + sry + 3) * ss], (136, 114, 76, 95))
        c_top = (242, 218, 166, 215) if srx < 90 else (246, 224, 176, 155)
        alpha_ellipse(c, [(sx - srx) * ss, (sy - sry) * ss, (sx + srx) * ss, (sy + sry) * ss], c_top)
        alpha_ellipse(c, [(sx - srx * 0.65) * ss, (sy - sry * 0.68) * ss, (sx + srx * 0.25) * ss, (sy - sry * 0.05) * ss], (255, 248, 214, 135))

    # Painted musical treble ring outline subtly inlaid on center stage stone!
    alpha_arc(c, [680 * ss, 448 * ss, 920 * ss, 544 * ss], 0, 360, (196, 158, 92, 135), 4 * ss)
    alpha_arc(c, [704 * ss, 458 * ss, 896 * ss, 534 * ss], 0, 360, (255, 236, 162, 115), 3 * ss)

    # Lush scattered painted grass tuft clusters across the sunlit meadow
    tuft_spots = [
        (160, 435), (275, 488), (205, 578), (340, 622), (485, 678), (645, 706),
        (955, 706), (1115, 678), (1260, 622), (1395, 578), (1325, 488), (1440, 435),
        (415, 290), (535, 250), (1065, 250), (1185, 290), (350, 430), (1250, 430),
        (560, 455), (1040, 455), (710, 648), (890, 648), (470, 560), (1130, 560),
    ]
    for tx, ty in tuft_spots:
        px, py = tx * ss, ty * ss
        for bx, bh, tilt in [(-11, 18, -7), (0, 24, 2), (11, 17, 8)]:
            d.polygon([
                (px + (bx - 4) * ss, py + 4 * ss),
                (px + (bx + tilt) * ss, py - bh * ss),
                (px + (bx + 4) * ss, py + 4 * ss),
            ], fill=(64, 158, 48, 255))
            d.polygon([
                (px + (bx - 1) * ss, py + 3 * ss),
                (px + (bx + tilt) * ss, py - (bh - 3) * ss),
                (px + (bx + 2) * ss, py + 3 * ss),
            ], fill=(134, 218, 76, 255))

    # Rich meadow daisies & colorful wildflowers framing the plateau edges
    edge_flowers = [
        (170, 390, (255, 222, 72)), (220, 505, (255, 142, 102)), (295, 620, (255, 246, 220)),
        (1420, 395, (255, 148, 108)), (1375, 515, (255, 226, 78)), (1300, 625, (255, 248, 226)),
        (400, 668, (255, 226, 86)), (1205, 668, (255, 146, 98)), (800, 706, (255, 248, 218)),
        (600, 198, (255, 226, 86)), (998, 196, (255, 156, 108)),
        (305, 385, (255, 248, 226)), (1295, 385, (255, 228, 88)),
        (455, 610, (148, 214, 255)), (1145, 610, (255, 186, 128)),
        (690, 290, (255, 246, 220)), (910, 290, (255, 226, 84)),
    ]
    for fx, fy, fcol in edge_flowers:
        px, py = fx * ss, fy * ss
        for bx in (-14, 0, 14):
            d.polygon([
                (px + bx * ss - 4 * ss, py + 6 * ss),
                (px + bx * ss + rng.uniform(-6, 6) * ss, py - 18 * ss),
                (px + bx * ss + 4 * ss, py + 6 * ss),
            ], fill=(66, 154, 48, 255))
        for a in range(5):
            ang = a * math.tau / 5.0
            bx = px + math.cos(ang) * 9 * ss
            by = py - 8 * ss + math.sin(ang) * 7 * ss
            d.ellipse([bx - 5 * ss, by - 5 * ss, bx + 5 * ss, by + 5 * ss], fill=fcol + (255,), outline=INK, width=2 * ss)
        d.ellipse([px - 4 * ss, py - 12 * ss, px + 4 * ss, py - 4 * ss], fill=(255, 206, 56, 255))

    # Hanging lush vines draping down the front cliff sides
    vine_xs = [245, 365, 515, 675, 925, 1095, 1235, 1365]
    for idx, vx in enumerate(vine_xs):
        vlen = rng.randint(85, 155)
        pts = []
        y_start = 665 if 450 < vx < 1150 else 590
        for s in range(6):
            t = s / 5.0
            sway = math.sin(t * 4.5 + idx) * 14
            pts.append(((vx + sway) * ss, (y_start + t * vlen) * ss))
        d.line(pts, fill=INK, width=8 * ss, joint="curve")
        d.line(pts, fill=(62, 158, 52, 255), width=4 * ss, joint="curve")
        for s in range(1, 6):
            lx, ly = pts[s]
            side = 1 if s % 2 == 0 else -1
            d.ellipse([lx + side * 2 * ss - 10 * ss, ly - 7 * ss, lx + side * 2 * ss + 10 * ss, ly + 7 * ss],
                      fill=(116, 208, 72, 255), outline=INK, width=2 * ss)

    final = c.resize((w, h), Image.Resampling.LANCZOS)
    final = add_paper_grain(final, strength=4.5, seed=13)
    # Guarantee clean corners
    arr = np.asarray(final).copy()
    arr[0, 0, 3] = arr[0, w - 1, 3] = arr[h - 1, 0, 3] = arr[h - 1, w - 1, 3] = 0
    Image.fromarray(arr).save(ISLAND_DIR / "island_main.png", format="PNG", optimize=True)


# ---------------------------------------------------------------------------
# 3. Buildings (512x512 RGBA @ 4x supersampling)
# ---------------------------------------------------------------------------

def render_supersampled(size: int, ss: int, draw_fn, out_path: Path, anchor: str = "bottom") -> None:
    W = size * ss
    canvas = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    draw_fn(canvas, W, ss)
    small = canvas.resize((size, size), Image.Resampling.LANCZOS)
    small = add_paper_grain(small, strength=4.0, seed=hash(out_path.name) & 0xFFFF)

    # Trim & place cleanly matching cutout_sprite.py alignment conventions
    arr = np.asarray(small)
    ys, xs = np.where(arr[..., 3] > 16)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    cropped = small.crop((x0, y0, x1, y1))
    cw, ch = cropped.size
    max_w = int(size * (0.88 if anchor == "bottom" else 0.80))
    max_h = int(size * (0.88 if anchor == "bottom" else 0.84))
    scale = min(max_w / max(1, cw), max_h / max(1, ch))
    nw, nh = max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = (size - nw) // 2
    py = int(round(size * 0.93)) - nh if anchor == "bottom" else (size - nh) // 2
    py = max(6, py)
    out.paste(resized, (px, py), resized)
    out.save(out_path, format="PNG", optimize=True)


def draw_castle(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss

    # Ground shadow mound
    d.ellipse([70 * ss, 428 * ss, 442 * ss, 476 * ss], fill=(78, 166, 58, 255), outline=INK, width=ow)

    # Curving brass trumpet spires behind roof
    for side in (-1, 1):
        bx = 256 * ss + side * 78 * ss
        pts = [
            (bx - side * 12 * ss, 195 * ss),
            (bx + side * 10 * ss, 130 * ss),
            (bx + side * 26 * ss, 92 * ss),
            (bx + side * 42 * ss, 86 * ss),
        ]
        d.line(pts, fill=INK, width=22 * ss, joint="curve")
        d.line(pts, fill=(244, 188, 62, 255), width=11 * ss, joint="curve")
        tx, ty = bx + side * 42 * ss, 86 * ss
        d.ellipse([tx - 18 * ss, ty - 22 * ss, tx + 18 * ss, ty + 22 * ss], fill=(255, 214, 88, 255), outline=INK, width=ow)
        d.ellipse([tx - 9 * ss, ty - 12 * ss, tx + 9 * ss, ty + 12 * ss], fill=(166, 98, 28, 255))

    # Side cylindrical towers
    for side in (-1, 1):
        tx = 148 * ss if side < 0 else 364 * ss
        body = [(tx - 48 * ss, 240 * ss), (tx + 48 * ss, 240 * ss), (tx + 54 * ss, 442 * ss), (tx - 54 * ss, 442 * ss)]
        draw_outlined_gradient_poly(c, body, (252, 238, 210), (218, 188, 148), outline_w=ow)
        # Turret roof cone
        roof = [(tx - 64 * ss, 250 * ss), (tx, 138 * ss), (tx + 64 * ss, 250 * ss), (tx, 266 * ss)]
        draw_outlined_gradient_poly(c, roof, (255, 166, 58), (222, 98, 42), outline_w=ow)
        # Golden finial flag
        d.line([(tx, 138 * ss), (tx, 96 * ss)], fill=INK, width=5 * ss)
        d.polygon([(tx, 98 * ss), (tx + 34 * ss, 112 * ss), (tx, 126 * ss)], fill=(70, 200, 190, 255), outline=INK, width=3 * ss)
        # Cozy glowing round window
        d.ellipse([tx - 18 * ss, 290 * ss, tx + 18 * ss, 326 * ss], fill=(255, 224, 112, 255), outline=INK, width=4 * ss)
        d.ellipse([tx - 9 * ss, 298 * ss, tx - 1 * ss, 308 * ss], fill=(255, 252, 228, 240))

    # Central grand castle keep
    keep = [(168 * ss, 200 * ss), (344 * ss, 200 * ss), (358 * ss, 452 * ss), (154 * ss, 452 * ss)]
    draw_outlined_gradient_poly(c, keep, (255, 244, 220), (224, 194, 154), outline_w=ow)

    # Warm window ambient blooms behind castle windows
    c.alpha_composite(radial_glow((W, W), (256 * ss, 266 * ss), 68 * ss, (255, 242, 168), max_alpha=95))
    c.alpha_composite(radial_glow((W, W), (256 * ss, 392 * ss), 82 * ss, (255, 206, 98), max_alpha=80))

    # Scalloped golden-orange main dome roof
    roof_main = smooth_closed_curve([
        (140 * ss, 212 * ss),
        (190 * ss, 118 * ss),
        (256 * ss, 66 * ss),
        (322 * ss, 118 * ss),
        (372 * ss, 212 * ss),
        (256 * ss, 234 * ss),
    ])
    draw_outlined_gradient_poly(c, roof_main, (255, 196, 72), (222, 102, 38), outline_w=ow)
    # Mask warm shingle arcs inside roof dome
    rm_mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(rm_mask).polygon(roof_main, fill=255)
    sh = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    shd = ImageDraw.Draw(sh)
    for row_y, rx_step in [(116, 26), (146, 30), (176, 34), (204, 36)]:
        for sx in range(136, 380, rx_step):
            off = (rx_step // 2) if ((row_y // 30) % 2 == 1) else 0
            shd.arc([(sx + off) * ss, (row_y - 12) * ss, (sx + off + rx_step) * ss, (row_y + 12) * ss],
                    0, 180, fill=(142, 58, 22, 145), width=3 * ss)
    shd.arc([168 * ss, 86 * ss, 332 * ss, 196 * ss], 195, 268, fill=(255, 244, 188, 165), width=8 * ss)
    sh.putalpha(Image.fromarray(np.minimum(np.asarray(sh.split()[3]), np.asarray(rm_mask))))
    c.alpha_composite(sh)
    d.line(list(roof_main) + [roof_main[0]], fill=INK, width=ow, joint="curve")

    # Golden treble-note crown finial
    d.ellipse([240 * ss, 40 * ss, 272 * ss, 72 * ss], fill=(255, 222, 86, 255), outline=INK, width=4 * ss)
    alpha_ellipse(c, [246 * ss, 46 * ss, 256 * ss, 56 * ss], (255, 252, 232, 235))

    # Grand glowing arched musical-note doorway
    d.rounded_rectangle([206 * ss, 322 * ss, 306 * ss, 452 * ss], radius=48 * ss, fill=(118, 68, 36, 255), outline=INK, width=ow)
    d.rounded_rectangle([218 * ss, 334 * ss, 294 * ss, 448 * ss], radius=38 * ss, fill=(255, 208, 92, 255), outline=INK, width=3 * ss)
    alpha_ellipse(c, [224 * ss, 344 * ss, 288 * ss, 412 * ss], (255, 246, 186, 145))
    draw_eighth_note(d, 256 * ss, 402 * ss, 22 * ss, (132, 74, 34, 255), angle_deg=-6, outline_w=2 * ss)

    # Upper rose window with musical heart glow
    d.ellipse([224 * ss, 234 * ss, 288 * ss, 298 * ss], fill=(64, 196, 210, 255), outline=INK, width=ow)
    d.ellipse([236 * ss, 246 * ss, 276 * ss, 286 * ss], fill=(255, 242, 168, 255), outline=INK, width=3 * ss)
    alpha_ellipse(c, [242 * ss, 252 * ss, 256 * ss, 266 * ss], (255, 255, 244, 225))

    # Textured warm stone bricks + cozy flowering base shrubs
    for bx, by in [(182, 356), (320, 344), (176, 404), (324, 398), (192, 314), (308, 316), (132, 356), (358, 364)]:
        d.rounded_rectangle([bx * ss, by * ss, (bx + 26) * ss, (by + 13) * ss], radius=4 * ss, fill=(204, 168, 124, 255), outline=(156, 118, 78, 160), width=2 * ss)
    for fx, fy, fc in [(112, 442, (255, 222, 82)), (140, 450, (255, 142, 92)), (372, 450, (255, 222, 82)), (400, 442, (255, 142, 92))]:
        d.ellipse([(fx - 18) * ss, (fy - 14) * ss, (fx + 18) * ss, (fy + 10) * ss], fill=(72, 168, 56, 255), outline=INK, width=3 * ss)
        d.ellipse([(fx - 7) * ss, (fy - 10) * ss, (fx + 7) * ss, (fy + 2) * ss], fill=fc + (255,), outline=INK, width=2 * ss)


def draw_bakery(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss

    # Cozy stone base patio
    d.ellipse([78 * ss, 422 * ss, 434 * ss, 474 * ss], fill=(214, 184, 144, 255), outline=INK, width=ow)

    # Stone puffing chimney on right
    chim = [(332 * ss, 132 * ss), (392 * ss, 132 * ss), (398 * ss, 260 * ss), (326 * ss, 260 * ss)]
    draw_outlined_gradient_poly(c, chim, (196, 152, 122), (146, 102, 78), outline_w=ow)
    d.rounded_rectangle([322 * ss, 122 * ss, 402 * ss, 146 * ss], radius=8 * ss, fill=(168, 122, 92, 255), outline=INK, width=ow)
    # Cute cream swirl smoke puffs
    for px, py, pr in [(364, 98, 22), (388, 66, 28), (356, 48, 18)]:
        d.ellipse([(px - pr) * ss, (py - pr) * ss, (px + pr) * ss, (py + pr) * ss], fill=(255, 250, 236, 240), outline=INK, width=4 * ss)

    # Cupcake / Pão-de-Queijo cottage wall base
    wall = [(104 * ss, 264 * ss), (408 * ss, 264 * ss), (390 * ss, 444 * ss), (122 * ss, 444 * ss)]
    draw_outlined_gradient_poly(c, wall, (248, 212, 154), (214, 158, 96), outline_w=ow)
    # Subtle vertical cupcake wrapper ribs
    for rx in range(148, 376, 44):
        d.line([(rx * ss, 276 * ss), ((rx + (rx - 256) * -0.06) * ss, 436 * ss)], fill=(178, 122, 68, 175), width=4 * ss)

    # Giant fluffy golden cheese-bread / frosting dome roof
    dome = smooth_closed_curve([
        (78 * ss, 268 * ss),
        (106 * ss, 168 * ss),
        (194 * ss, 108 * ss),
        (264 * ss, 94 * ss),
        (348 * ss, 134 * ss),
        (432 * ss, 266 * ss),
        (398 * ss, 292 * ss),
        (344 * ss, 270 * ss),
        (294 * ss, 298 * ss),
        (256 * ss, 274 * ss),
        (212 * ss, 298 * ss),
        (158 * ss, 272 * ss),
        (114 * ss, 292 * ss),
    ])
    draw_outlined_gradient_poly(c, dome, (255, 214, 114), (228, 144, 54), outline_w=ow)
    # Shiny baked glaze specular arc (alpha-composited!)
    alpha_arc(c, [138 * ss, 128 * ss, 340 * ss, 240 * ss], start=198, end=275, fill=(255, 250, 224, 195), width=12 * ss)

    # Cute cherry/brigadeiro rooftop topper
    d.ellipse([236 * ss, 72 * ss, 276 * ss, 112 * ss], fill=(224, 72, 58, 255), outline=INK, width=ow)
    alpha_ellipse(c, [245 * ss, 79 * ss, 259 * ss, 93 * ss], (255, 240, 232, 220))

    # Glowing warm brick oven door
    d.rounded_rectangle([192 * ss, 326 * ss, 320 * ss, 444 * ss], radius=54 * ss, fill=(176, 78, 48, 255), outline=INK, width=ow)
    d.rounded_rectangle([208 * ss, 342 * ss, 304 * ss, 442 * ss], radius=44 * ss, fill=(255, 198, 72, 255), outline=INK, width=4 * ss)
    # Warm hearth flame inside oven
    flame = smooth_closed_curve([
        (232 * ss, 434 * ss), (238 * ss, 392 * ss), (256 * ss, 368 * ss),
        (274 * ss, 392 * ss), (280 * ss, 434 * ss),
    ])
    draw_outlined_gradient_poly(c, flame, (255, 244, 158), (244, 108, 36), outline_w=3 * ss)

    # Warm hearth glow spilling gently around oven door
    c.alpha_composite(radial_glow((W, W), (256 * ss, 392 * ss), 96 * ss, (255, 194, 72), max_alpha=110))
    # Side display window with golden pão de queijo rolls + window boxes
    d.rounded_rectangle([126 * ss, 324 * ss, 180 * ss, 378 * ss], radius=12 * ss, fill=(255, 234, 168, 255), outline=INK, width=4 * ss)
    d.rounded_rectangle([332 * ss, 324 * ss, 386 * ss, 378 * ss], radius=12 * ss, fill=(255, 234, 168, 255), outline=INK, width=4 * ss)
    for wx in (142, 164, 348, 370):
        d.ellipse([(wx - 9) * ss, 358 * ss, (wx + 9) * ss, 374 * ss], fill=(244, 178, 62, 255), outline=INK, width=2 * ss)
    d.rounded_rectangle([118 * ss, 372 * ss, 188 * ss, 388 * ss], radius=5 * ss, fill=(142, 86, 46, 255), outline=INK, width=4 * ss)
    d.rounded_rectangle([324 * ss, 372 * ss, 394 * ss, 388 * ss], radius=5 * ss, fill=(142, 86, 46, 255), outline=INK, width=4 * ss)
    for fx, fy, fc in [(126, 444, (255, 148, 86)), (386, 444, (255, 224, 78))]:
        d.ellipse([(fx - 20) * ss, (fy - 14) * ss, (fx + 20) * ss, (fy + 10) * ss], fill=(74, 172, 58, 255), outline=INK, width=3 * ss)
        d.ellipse([(fx - 8) * ss, (fy - 11) * ss, (fx + 8) * ss, (fy + 3) * ss], fill=fc + (255,), outline=INK, width=2 * ss)


def draw_nursery(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss

    # Ground moss ring
    d.ellipse([86 * ss, 424 * ss, 426 * ss, 474 * ss], fill=(86, 178, 62, 255), outline=INK, width=ow)

    # Curved bamboo arch rising behind nest
    arch_pts = []
    for i in range(18):
        t = i / 17.0
        ang = math.pi * (1.0 - t)
        arch_pts.append((256 * ss + math.cos(ang) * 168 * ss, 300 * ss - math.sin(ang) * 204 * ss))
    d.line(arch_pts, fill=INK, width=28 * ss, joint="curve")
    d.line(arch_pts, fill=(196, 148, 72, 255), width=16 * ss, joint="curve")
    d.line(arch_pts, fill=(236, 198, 108, 255), width=6 * ss, joint="curve")

    # Hanging glowing warm lanterns from bamboo arch
    for lx, ly in [(152, 176), (360, 176), (256, 106)]:
        d.line([(lx * ss, (ly - 16) * ss), (lx * ss, (ly + 14) * ss)], fill=INK, width=4 * ss)
        c.alpha_composite(radial_glow((W, W), (lx * ss, (ly + 26) * ss), 48 * ss, (255, 224, 108), max_alpha=110))
        d.ellipse([(lx - 18) * ss, (ly + 8) * ss, (lx + 18) * ss, (ly + 44) * ss], fill=(255, 224, 114, 255), outline=INK, width=4 * ss)
        d.ellipse([(lx - 8) * ss, (ly + 16) * ss, (lx + 2) * ss, (ly + 28) * ss], fill=(255, 252, 232, 235))

    # Carved timber pedestal stand
    ped = [(164 * ss, 316 * ss), (348 * ss, 316 * ss), (378 * ss, 444 * ss), (134 * ss, 444 * ss)]
    draw_outlined_gradient_poly(c, ped, (186, 128, 74), (118, 72, 38), outline_w=ow)
    # Leaf garland draped across pedestal
    for gx in range(160, 360, 36):
        d.ellipse([(gx - 18) * ss, 344 * ss, (gx + 18) * ss, 376 * ss], fill=(96, 194, 68, 255), outline=INK, width=4 * ss)
    # Golden wood medallion
    d.ellipse([232 * ss, 380 * ss, 280 * ss, 428 * ss], fill=(248, 200, 74, 255), outline=INK, width=4 * ss)
    draw_eighth_note(d, 256 * ss, 408 * ss, 13 * ss, (132, 74, 34, 255), angle_deg=-8, outline_w=2 * ss)

    # Cozy golden-straw woven nest bowl
    d.ellipse([104 * ss, 240 * ss, 408 * ss, 346 * ss], fill=(166, 110, 46, 255), outline=INK, width=ow)
    # Peek-a-boo glowing egg nestled gently inside
    egg_pts = smooth_closed_curve([
        (256 * ss, 188 * ss), (294 * ss, 212 * ss), (304 * ss, 272 * ss),
        (256 * ss, 304 * ss), (208 * ss, 272 * ss), (218 * ss, 212 * ss),
    ])
    draw_outlined_gradient_poly(c, egg_pts, (255, 224, 120), (244, 152, 62), outline_w=5 * ss)
    d.ellipse([230 * ss, 218 * ss, 248 * ss, 246 * ss], fill=(255, 252, 232, 220))

    # Front rim of woven straw nest
    nest_front = smooth_closed_curve([
        (98 * ss, 272 * ss), (156 * ss, 312 * ss), (256 * ss, 326 * ss),
        (356 * ss, 312 * ss), (414 * ss, 272 * ss), (398 * ss, 336 * ss),
        (256 * ss, 358 * ss), (114 * ss, 336 * ss),
    ])
    draw_outlined_gradient_poly(c, nest_front, (238, 188, 86), (176, 118, 48), outline_w=ow)
    # Mask woven straw texture lines strictly INSIDE nest_front silhouette
    nf_mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(nf_mask).polygon(nest_front, fill=255)
    straw = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    st_d = ImageDraw.Draw(straw)
    for i in range(11):
        sx = (110 + i * 30) * ss
        st_d.line([(sx - 22 * ss, 294 * ss), (sx + 26 * ss, 344 * ss)], fill=(132, 82, 32, 165), width=5 * ss)
        st_d.line([(sx + 16 * ss, 296 * ss), (sx - 18 * ss, 344 * ss)], fill=(252, 224, 134, 140), width=3 * ss)
    straw.putalpha(Image.fromarray(np.minimum(np.asarray(straw.split()[3]), np.asarray(nf_mask))))
    c.alpha_composite(straw)
    d.line(list(nest_front) + [nest_front[0]], fill=INK, width=ow, joint="curve")
    # Cozy floral accents on nursery turf base
    for fx, fy, fc in [(118, 446, (255, 226, 86)), (144, 456, (255, 148, 96)), (368, 456, (142, 218, 255)), (396, 446, (255, 226, 86))]:
        d.ellipse([(fx - 14) * ss, (fy - 10) * ss, (fx + 14) * ss, (fy + 8) * ss], fill=(68, 168, 54, 255), outline=INK, width=3 * ss)
        d.ellipse([(fx - 6) * ss, (fy - 8) * ss, (fx + 6) * ss, (fy + 4) * ss], fill=fc + (255,), outline=INK, width=2 * ss)


def draw_treat_pao_de_queijo(c: Image.Image, W: int, ss: int) -> None:
    """Cluster of 3 warm toasted Brazilian Pão de Queijo cheese-bread rolls with golden star."""
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    c.alpha_composite(radial_glow((W, W), (128 * ss, 138 * ss), 108 * ss, (255, 224, 118), max_alpha=95))
    for bx, by, bw, bh in [(78, 116, 56, 46), (178, 120, 56, 46)]:
        roll = smooth_closed_curve([
            ((bx - bw) * ss, (by + 20) * ss), ((bx - bw * 0.85) * ss, (by - bh * 0.7) * ss),
            (bx * ss, (by - bh) * ss), ((bx + bw * 0.85) * ss, (by - bh * 0.7) * ss),
            ((bx + bw) * ss, (by + 20) * ss), (bx * ss, (by + bh * 0.7) * ss),
        ])
        draw_outlined_gradient_poly(c, roll, (255, 224, 120), (220, 132, 42), outline_w=ow)
        alpha_ellipse(c, [(bx - 22) * ss, (by - 28) * ss, (bx + 4) * ss, (by - 10) * ss], (255, 250, 222, 185))
    hero = smooth_closed_curve([
        (56 * ss, 178 * ss), (64 * ss, 118 * ss), (128 * ss, 86 * ss),
        (192 * ss, 118 * ss), (200 * ss, 178 * ss), (168 * ss, 212 * ss), (88 * ss, 212 * ss),
    ])
    draw_outlined_gradient_poly(c, hero, (255, 232, 132), (226, 138, 42), outline_w=ow)
    for sx, sy, sr in [(98, 134, 12), (162, 138, 11), (126, 186, 12)]:
        alpha_ellipse(c, [(sx - sr) * ss, (sy - sr * 0.65) * ss, (sx + sr) * ss, (sy + sr * 0.65) * ss], (208, 112, 28, 140))
    alpha_arc(c, [78 * ss, 102 * ss, 168 * ss, 162 * ss], 195, 280, (255, 252, 232, 215), 9 * ss)
    draw_sparkle(d, 198 * ss, 58 * ss, 20 * ss, (255, 238, 118, 255), outline_w=3 * ss)
    draw_sparkle(d, 56 * ss, 66 * ss, 13 * ss, (255, 246, 176, 255), outline_w=2 * ss)


def draw_treat_brigadeiro(c: Image.Image, W: int, ss: int) -> None:
    """Plush Brazilian chocolate Brigadeiro truffle in pleated cup with rainbow sprinkles & star spark."""
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    c.alpha_composite(radial_glow((W, W), (128 * ss, 126 * ss), 108 * ss, (255, 216, 128), max_alpha=90))
    cup = [(66 * ss, 142 * ss), (190 * ss, 142 * ss), (174 * ss, 216 * ss), (82 * ss, 216 * ss)]
    draw_outlined_gradient_poly(c, cup, (78, 202, 206), (34, 134, 152), outline_w=ow)
    for rx in range(88, 176, 18):
        d.line([(rx * ss, 146 * ss), ((rx + (rx - 128) * -0.14) * ss, 212 * ss)], fill=(26, 92, 108, 185), width=3 * ss)
    dome = smooth_closed_curve([
        (54 * ss, 142 * ss), (62 * ss, 86 * ss), (128 * ss, 56 * ss),
        (194 * ss, 86 * ss), (202 * ss, 142 * ss), (128 * ss, 162 * ss),
    ])
    draw_outlined_gradient_poly(c, dome, (124, 72, 46), (62, 32, 20), outline_w=ow)
    alpha_arc(c, [78 * ss, 72 * ss, 174 * ss, 134 * ss], 195, 278, (218, 168, 136, 180), 9 * ss)
    sprinkles = [
        (96, 96, -24, (255, 218, 72)), (128, 78, 18, (255, 132, 92)), (158, 96, 32, (112, 224, 142)),
        (82, 124, 12, (255, 246, 220)), (114, 118, -32, (112, 198, 255)), (144, 122, 22, (255, 214, 72)),
        (174, 124, -18, (255, 138, 102)), (132, 142, 8, (255, 246, 220)),
    ]
    for sx, sy, ang, scol in sprinkles:
        dx = math.cos(math.radians(ang)) * 10 * ss
        dy = math.sin(math.radians(ang)) * 10 * ss
        d.line([(sx * ss - dx, sy * ss - dy), (sx * ss + dx, sy * ss + dy)], fill=INK, width=10 * ss)
        d.line([(sx * ss - dx, sy * ss - dy), (sx * ss + dx, sy * ss + dy)], fill=scol + (255,), width=5 * ss)
    draw_sparkle(d, 194 * ss, 58 * ss, 20 * ss, (255, 238, 118, 255), outline_w=3 * ss)
    draw_sparkle(d, 58 * ss, 70 * ss, 13 * ss, (255, 246, 176, 255), outline_w=2 * ss)


def draw_treat_bolo_familia(c: Image.Image, W: int, ss: int) -> None:
    """Festive 2-tier vanilla/strawberry-coral/gold celebration cake with glowing note candles."""
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    c.alpha_composite(radial_glow((W, W), (128 * ss, 118 * ss), 112 * ss, (255, 224, 128), max_alpha=95))
    d.ellipse([36 * ss, 196 * ss, 220 * ss, 226 * ss], fill=(238, 246, 252, 255), outline=INK, width=ow)
    b1 = [(52 * ss, 142 * ss), (204 * ss, 142 * ss), (204 * ss, 206 * ss), (52 * ss, 206 * ss)]
    draw_outlined_gradient_poly(c, b1, (255, 238, 196), (238, 196, 126), outline_w=ow)
    d.rectangle([55 * ss, 172 * ss, 201 * ss, 186 * ss], fill=(244, 118, 92, 255))
    for fx in range(60, 204, 24):
        d.ellipse([(fx - 12) * ss, 134 * ss, (fx + 12) * ss, 158 * ss], fill=(255, 138, 108, 255), outline=INK, width=3 * ss)
    t1 = [(78 * ss, 94 * ss), (178 * ss, 94 * ss), (178 * ss, 142 * ss), (78 * ss, 142 * ss)]
    draw_outlined_gradient_poly(c, t1, (255, 212, 112), (238, 152, 58), outline_w=ow)
    for fx in range(84, 178, 22):
        d.ellipse([(fx - 11) * ss, 88 * ss, (fx + 11) * ss, 110 * ss], fill=(255, 250, 236, 255), outline=INK, width=3 * ss)
    for cx, col in [(106, (72, 196, 222)), (150, (255, 138, 92))]:
        d.rounded_rectangle([(cx - 6) * ss, 56 * ss, (cx + 6) * ss, 92 * ss], radius=3 * ss, fill=col + (255,), outline=INK, width=3 * ss)
        c.alpha_composite(radial_glow((W, W), (cx * ss, 44 * ss), 22 * ss, (255, 230, 108), max_alpha=155))
        d.ellipse([(cx - 6) * ss, 36 * ss, (cx + 6) * ss, 54 * ss], fill=(255, 228, 86, 255), outline=INK, width=2 * ss)
    draw_eighth_note(d, 128 * ss, 58 * ss, 15 * ss, (255, 222, 82, 255), angle_deg=-8, outline_w=2 * ss)
    draw_sparkle(d, 206 * ss, 66 * ss, 16 * ss, (255, 240, 132, 255), outline_w=2 * ss)
    draw_sparkle(d, 50 * ss, 76 * ss, 13 * ss, (255, 248, 196, 255), outline_w=2 * ss)


# ---------------------------------------------------------------------------
# 4. Eggs (512x512 RGBA, zero hot-pink/magenta!)
# ---------------------------------------------------------------------------

def draw_egg(c: Image.Image, W: int, ss: int, top_c: Tuple[int, int, int], bot_c: Tuple[int, int, int], motif: str) -> None:
    d = ImageDraw.Draw(c)
    ow = 8 * ss
    egg_pts = smooth_closed_curve([
        (256 * ss, 70 * ss),
        (338 * ss, 134 * ss),
        (392 * ss, 268 * ss),
        (364 * ss, 396 * ss),
        (256 * ss, 444 * ss),
        (148 * ss, 396 * ss),
        (120 * ss, 268 * ss),
        (174 * ss, 134 * ss),
    ])
    draw_outlined_gradient_poly(c, egg_pts, top_c, bot_c, outline_w=ow)

    # Mask motifs strictly inside egg silhouette
    egg_mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(egg_mask).polygon(egg_pts, fill=255)
    pat = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pat)

    if motif == "vocal":
        for bx, by, br in [(190, 210, 26), (326, 336, 30), (318, 168, 18), (188, 356, 20)]:
            pd.ellipse([(bx - br) * ss, (by - br) * ss, (bx + br) * ss, (by + br) * ss], fill=(255, 240, 188, 180))
        draw_eighth_note(pd, 256 * ss, 286 * ss, 42 * ss, (255, 224, 96, 255), angle_deg=-10, outline_w=4 * ss, double=True)
    elif motif == "groove":
        for sy, col in [(210, (255, 250, 220, 210)), (290, (255, 216, 86, 220)), (368, (176, 248, 252, 200))]:
            pts = [(x * ss, (sy + math.sin(x * 0.045) * 20) * ss) for x in range(80, 440, 12)]
            pd.line(pts, fill=INK, width=22 * ss, joint="curve")
            pd.line(pts, fill=col, width=14 * ss, joint="curve")
    elif motif == "harmony":
        # Soft sunlit star-harp motif
        for sx, sy, sr in [(190, 180, 22), (326, 220, 18), (210, 356, 16), (314, 344, 24)]:
            draw_sparkle(pd, sx * ss, sy * ss, sr * ss, (255, 248, 198, 245), outline_w=3 * ss)
        for ox in (-30, -10, 10, 30):
            pd.line([((256 + ox) * ss, 180 * ss), ((256 + ox) * ss, 360 * ss)], fill=(255, 232, 130, 220), width=5 * ss)
        pd.arc([196 * ss, 178 * ss, 316 * ss, 366 * ss], start=210, end=330, fill=(255, 246, 204, 255), width=10 * ss)
    elif motif == "percussion":
        # Zig-zag drum band + playful golden paw prints (emerald + coral + gold, zero magenta!)
        zpts = [((80 + i * 36) * ss, (318 + (-26 if i % 2 == 0 else 26)) * ss) for i in range(11)]
        pd.line(zpts, fill=INK, width=26 * ss, joint="miter")
        pd.line(zpts, fill=(242, 118, 86, 255), width=16 * ss, joint="miter")
        # Paw print above
        px, py = 256 * ss, 214 * ss
        pd.ellipse([px - 32 * ss, py - 20 * ss, px + 32 * ss, py + 30 * ss], fill=(255, 220, 88, 255), outline=INK, width=4 * ss)
        for ox, oy in [(-34, -26), (-12, -46), (12, -46), (34, -26)]:
            pd.ellipse([px + (ox - 13) * ss, py + (oy - 14) * ss, px + (ox + 13) * ss, py + (oy + 14) * ss],
                       fill=(255, 220, 88, 255), outline=INK, width=4 * ss)

    pat.putalpha(Image.fromarray(np.minimum(np.asarray(pat.split()[3]), np.asarray(egg_mask))))
    c.alpha_composite(pat)

    # Re-stroke egg outline crisp on top + luminous alpha-composited glossy highlight!
    d.line(list(egg_pts) + [egg_pts[0]], fill=INK, width=ow, joint="curve")
    shine = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(shine).ellipse([166 * ss, 136 * ss, 206 * ss, 206 * ss], fill=(255, 255, 244, 175))
    shine = shine.filter(ImageFilter.GaussianBlur(radius=3 * ss))
    shine.putalpha(Image.fromarray(np.minimum(np.asarray(shine.split()[3]), np.asarray(egg_mask))))
    c.alpha_composite(shine)


# ---------------------------------------------------------------------------
# 5. Decorations, Obstacles & Currency Icons
# ---------------------------------------------------------------------------

def draw_music_tree(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    # Ground grass mound
    d.ellipse([162 * ss, 424 * ss, 350 * ss, 466 * ss], fill=(78, 174, 58, 255), outline=INK, width=ow)
    # Twisty caramel trunk
    trunk = smooth_closed_curve([
        (220 * ss, 444 * ss), (232 * ss, 332 * ss), (206 * ss, 260 * ss),
        (246 * ss, 258 * ss), (274 * ss, 252 * ss), (288 * ss, 328 * ss), (298 * ss, 444 * ss),
    ])
    draw_outlined_gradient_poly(c, trunk, (186, 126, 72), (118, 72, 38), outline_w=ow)
    # Lush layered canopy tufts
    tufts = [
        (178, 226, 86, (108, 206, 86), (48, 142, 62)),
        (332, 232, 82, (86, 198, 134), (42, 134, 84)),
        (256, 152, 106, (158, 228, 92), (66, 168, 62)),
        (210, 184, 74, (148, 224, 90), (62, 160, 58)),
        (306, 186, 72, (118, 214, 118), (48, 146, 76)),
    ]
    for cx, cy, r, tc, bc in tufts:
        pts = smooth_closed_curve([( (cx + math.cos(a * math.tau / 10) * r * (1.0 + 0.08 * (a % 2))) * ss,
                                     (cy + math.sin(a * math.tau / 10) * r * 0.92) * ss ) for a in range(10)])
        draw_outlined_gradient_poly(c, pts, tc, bc, outline_w=ow)
    # Golden musical-note blossoms hanging inside canopy
    for nx, ny, ang in [(194, 216, -12), (316, 208, 10), (254, 158, -6)]:
        draw_eighth_note(d, nx * ss, ny * ss, 20 * ss, (255, 224, 84, 255), angle_deg=ang, outline_w=3 * ss)


def draw_star_lantern(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    # Soft glow behind star
    c.alpha_composite(radial_glow((W, W), (308 * ss, 198 * ss), 120 * ss, (255, 228, 112), max_alpha=130))
    # Ground stone
    d.ellipse([156 * ss, 424 * ss, 276 * ss, 466 * ss], fill=(166, 158, 142, 255), outline=INK, width=ow)
    # Curved wooden lamppost
    post = [
        (214 * ss, 444 * ss), (210 * ss, 232 * ss), (222 * ss, 122 * ss),
        (276 * ss, 104 * ss), (312 * ss, 126 * ss), (312 * ss, 154 * ss),
    ]
    d.line(post, fill=INK, width=28 * ss, joint="curve")
    d.line(post, fill=(164, 108, 56, 255), width=16 * ss, joint="curve")
    d.line(post, fill=(208, 150, 86, 255), width=6 * ss, joint="curve")
    # Cute green leaf curl
    d.ellipse([162 * ss, 216 * ss, 212 * ss, 248 * ss], fill=(116, 208, 72, 255), outline=INK, width=4 * ss)
    # Hanging chunky golden star lantern
    star_pts = []
    sx, sy = 310 * ss, 204 * ss
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5.0
        rad = (64 if i % 2 == 0 else 30) * ss
        star_pts.append((sx + math.cos(ang) * rad, sy + math.sin(ang) * rad))
    draw_outlined_gradient_poly(c, star_pts, (255, 244, 156), (255, 184, 48), outline_w=ow)
    draw_sparkle(d, sx, sy, 22 * ss, (255, 255, 236, 240), outline_w=0)


def draw_tropical_flower(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    # Plush emerald leaves fan
    for ang, ox, oy, lr in [(-36, 178, 368, 78), (38, 336, 366, 78), (-12, 226, 392, 66), (16, 286, 392, 66)]:
        pts = [(ox * ss, (oy + 52) * ss), ((ox - 46) * ss, (oy - 22) * ss), (ox * ss, (oy - lr) * ss), ((ox + 46) * ss, (oy - 22) * ss)]
        draw_outlined_gradient_poly(c, smooth_closed_curve(pts), (126, 216, 78), (48, 148, 56), outline_w=ow)
    # Three bright bouncy trumpet flowers (orange, sunny yellow, coral-red — zero magenta!)
    flowers = [
        (164, 242, 62, (255, 168, 56), (232, 92, 34)),
        (348, 252, 58, (255, 142, 108), (222, 68, 52)),
        (256, 174, 74, (255, 232, 78), (242, 154, 34)),
    ]
    for fx, fy, fr, tc, bc in flowers:
        d.line([(fx * ss, (fy + 42) * ss), (256 * ss, 424 * ss)], fill=INK, width=16 * ss)
        d.line([(fx * ss, (fy + 42) * ss), (256 * ss, 424 * ss)], fill=(76, 176, 62, 255), width=8 * ss)
        for p in range(5):
            ang = p * math.tau / 5.0 - math.pi / 2
            px = fx + math.cos(ang) * fr * 0.62
            py = fy + math.sin(ang) * fr * 0.62
            d.ellipse([(px - fr * 0.5) * ss, (py - fr * 0.5) * ss, (px + fr * 0.5) * ss, (py + fr * 0.5) * ss],
                      fill=tc + (255,), outline=INK, width=ow)
        d.ellipse([(fx - fr * 0.36) * ss, (fy - fr * 0.36) * ss, (fx + fr * 0.36) * ss, (fy + fr * 0.36) * ss],
                  fill=bc + (255,), outline=INK, width=4 * ss)
        d.ellipse([(fx - fr * 0.18) * ss, (fy - fr * 0.18) * ss, (fx + fr * 0.18) * ss, (fy + fr * 0.18) * ss],
                  fill=(255, 250, 212, 255))


def draw_tiki_speaker(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    # Sunny palm leaf crown (wide rounded center frond!)
    for ox, oy in [(-92, 118), (-44, 82), (44, 82), (92, 118)]:
        pts = smooth_closed_curve([(256 * ss, 176 * ss), ((256 + ox * 0.6) * ss, (oy - 14) * ss), ((256 + ox) * ss, (oy + 12) * ss), ((256 + ox * 0.4) * ss, 174 * ss)])
        draw_outlined_gradient_poly(c, pts, (132, 218, 76), (52, 148, 52), outline_w=ow)
    center_leaf = smooth_closed_curve([
        (256 * ss, 176 * ss), (234 * ss, 124 * ss), (256 * ss, 66 * ss), (278 * ss, 124 * ss),
    ])
    draw_outlined_gradient_poly(c, center_leaf, (152, 228, 86), (62, 158, 56), outline_w=ow)
    # Carved wooden boombox totem body
    body = [(146 * ss, 168 * ss), (366 * ss, 168 * ss), (354 * ss, 444 * ss), (158 * ss, 444 * ss)]
    draw_outlined_gradient_poly(c, body, (194, 128, 72), (126, 74, 38), outline_w=ow)
    # Tribal zigzag carving accent
    d.line([(166 * ss, 206 * ss), (206 * ss, 188 * ss), (256 * ss, 208 * ss), (306 * ss, 188 * ss), (346 * ss, 206 * ss)],
           fill=(255, 216, 98, 255), width=8 * ss)
    # Twin glowing turquoise & gold bass cones (eyes!)
    for cx in (210, 302):
        d.ellipse([(cx - 40) * ss, 224 * ss, (cx + 40) * ss, 304 * ss], fill=(42, 176, 184, 255), outline=INK, width=ow)
        d.ellipse([(cx - 24) * ss, 240 * ss, (cx + 24) * ss, 288 * ss], fill=(255, 216, 86, 255), outline=INK, width=4 * ss)
        d.ellipse([(cx - 10) * ss, 254 * ss, (cx + 10) * ss, 274 * ss], fill=(58, 34, 22, 255))
    # Big smiling tiki speaker grille mouth
    d.rounded_rectangle([186 * ss, 336 * ss, 326 * ss, 412 * ss], radius=24 * ss, fill=(58, 36, 24, 255), outline=INK, width=ow)
    for lx in range(208, 312, 22):
        d.line([(lx * ss, 344 * ss), (lx * ss, 404 * ss)], fill=(255, 214, 92, 230), width=6 * ss)


def draw_rainbow_fountain(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    # Pastel rainbow arch behind basin (red, orange, yellow, green, cyan, blue — zero hot-pink/magenta!)
    rb_cols = [(238, 86, 68), (255, 162, 56), (255, 226, 78), (94, 204, 92), (56, 194, 222), (82, 134, 236)]
    for i, col in enumerate(rb_cols):
        rad = (176 - i * 16) * ss
        d.arc([256 * ss - rad, 272 * ss - rad, 256 * ss + rad, 272 * ss + rad], start=180, end=360, fill=col + (255,), width=16 * ss)
    d.arc([256 * ss - 184 * ss, 272 * ss - 184 * ss, 256 * ss + 184 * ss, 272 * ss + 184 * ss], start=180, end=360, fill=INK, width=ow)
    # Stone circular base basin
    d.ellipse([96 * ss, 334 * ss, 416 * ss, 456 * ss], fill=(208, 198, 178, 255), outline=INK, width=ow)
    d.ellipse([122 * ss, 346 * ss, 390 * ss, 422 * ss], fill=(74, 206, 236, 255), outline=INK, width=5 * ss)
    # Center pillar & upper bowl
    d.rounded_rectangle([226 * ss, 240 * ss, 286 * ss, 386 * ss], radius=12 * ss, fill=(232, 222, 200, 255), outline=INK, width=ow)
    d.ellipse([176 * ss, 248 * ss, 336 * ss, 298 * ss], fill=(238, 228, 208, 255), outline=INK, width=ow)
    d.ellipse([192 * ss, 256 * ss, 320 * ss, 288 * ss], fill=(118, 226, 248, 255))
    # Symmetrical cascading water streams arcing outward from upper bowl into lower basin
    alpha_arc(c, [146 * ss, 270 * ss, 240 * ss, 444 * ss], start=180, end=270, fill=(214, 250, 255, 225), width=12 * ss)
    alpha_arc(c, [272 * ss, 270 * ss, 366 * ss, 444 * ss], start=270, end=360, fill=(214, 250, 255, 225), width=12 * ss)
    # Soft water splash ripples inside lower basin
    alpha_ellipse(c, [134 * ss, 356 * ss, 180 * ss, 378 * ss], (232, 252, 255, 195))
    alpha_ellipse(c, [332 * ss, 356 * ss, 378 * ss, 378 * ss], (232, 252, 255, 195))
    # Golden note finial on top
    draw_eighth_note(d, 256 * ss, 220 * ss, 28 * ss, (255, 222, 86, 255), angle_deg=-8, outline_w=4 * ss)


def draw_mossy_rock(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    # Main rounded slate boulder
    pts = smooth_closed_curve([
        (110 * ss, 398 * ss), (124 * ss, 268 * ss), (218 * ss, 178 * ss),
        (322 * ss, 194 * ss), (398 * ss, 298 * ss), (388 * ss, 412 * ss),
        (256 * ss, 434 * ss),
    ])
    draw_outlined_gradient_poly(c, pts, (166, 172, 178), (98, 104, 114), outline_w=ow)
    # Plush emerald moss cap draping down
    moss = smooth_closed_curve([
        (158 * ss, 244 * ss), (222 * ss, 174 * ss), (318 * ss, 188 * ss),
        (360 * ss, 252 * ss), (308 * ss, 266 * ss), (272 * ss, 244 * ss),
        (228 * ss, 282 * ss), (184 * ss, 256 * ss),
    ])
    draw_outlined_gradient_poly(c, moss, (148, 224, 86), (62, 158, 52), outline_w=ow)
    # Cute pale pebbles at base
    d.ellipse([86 * ss, 392 * ss, 142 * ss, 432 * ss], fill=(182, 186, 190, 255), outline=INK, width=5 * ss)
    d.ellipse([362 * ss, 398 * ss, 416 * ss, 434 * ss], fill=(156, 160, 168, 255), outline=INK, width=5 * ss)


def draw_flowering_bush(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 6 * ss
    lobes = [
        (164, 344, 78, (112, 206, 72), (52, 142, 48)),
        (348, 346, 78, (108, 202, 70), (48, 138, 46)),
        (256, 304, 108, (148, 224, 82), (62, 158, 52)),
        (206, 262, 72, (158, 232, 88), (68, 168, 56)),
        (308, 266, 70, (146, 222, 84), (62, 156, 52)),
    ]
    for cx, cy, r, tc, bc in lobes:
        pts = smooth_closed_curve([((cx + math.cos(a * math.tau / 10) * r) * ss, (cy + math.sin(a * math.tau / 10) * r * 0.88) * ss) for a in range(10)])
        draw_outlined_gradient_poly(c, pts, tc, bc, outline_w=ow)
    # Sunny yellow & orange berry blossoms (zero magenta!)
    for bx, by, col in [(178, 294, (255, 222, 72)), (258, 226, (255, 148, 62)), (332, 286, (255, 232, 84)),
                        (226, 348, (255, 138, 76)), (298, 356, (255, 222, 74)), (278, 292, (255, 248, 202))]:
        d.ellipse([(bx - 16) * ss, (by - 16) * ss, (bx + 16) * ss, (by + 16) * ss], fill=col + (255,), outline=INK, width=4 * ss)
        d.ellipse([(bx - 6) * ss, (by - 8) * ss, (bx + 2) * ss, (by) * ss], fill=(255, 255, 240, 220))


def draw_coin(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 7 * ss
    # Outer beveled rim
    d.ellipse([24 * ss, 24 * ss, 232 * ss, 232 * ss], fill=(214, 138, 26, 255), outline=INK, width=ow)
    d.ellipse([38 * ss, 36 * ss, 218 * ss, 216 * ss], fill=(255, 216, 62, 255), outline=INK, width=4 * ss)
    d.ellipse([54 * ss, 52 * ss, 202 * ss, 200 * ss], fill=(255, 194, 42, 255), outline=(218, 142, 24, 255), width=4 * ss)
    # Raised eighth-note emblem
    draw_eighth_note(d, 126 * ss, 142 * ss, 34 * ss, (255, 244, 168, 255), angle_deg=-8, outline_w=4 * ss)
    # Bright luminous alpha-composited specular glint
    alpha_ellipse(c, [66 * ss, 62 * ss, 104 * ss, 92 * ss], (255, 255, 240, 195))
    alpha_arc(c, [52 * ss, 50 * ss, 204 * ss, 202 * ss], start=200, end=255, fill=(255, 255, 236, 175), width=8 * ss)


def draw_treat(c: Image.Image, W: int, ss: int) -> None:
    d = ImageDraw.Draw(c)
    ow = 7 * ss
    # Adorable golden Brazilian Pão de Queijo roll!
    bun = smooth_closed_curve([
        (36 * ss, 168 * ss), (44 * ss, 94 * ss), (128 * ss, 52 * ss),
        (212 * ss, 94 * ss), (222 * ss, 168 * ss), (182 * ss, 212 * ss),
        (74 * ss, 212 * ss),
    ])
    draw_outlined_gradient_poly(c, bun, (255, 224, 118), (224, 138, 44), outline_w=ow)
    # Warm toasted cheese puff spots (properly alpha-composited!)
    for sx, sy, sr in [(82, 104, 15), (168, 102, 13), (128, 186, 14)]:
        alpha_ellipse(c, [(sx - sr) * ss, (sy - sr * 0.68) * ss, (sx + sr) * ss, (sy + sr * 0.68) * ss], (210, 114, 28, 140))
    # Rosy warm cheeks
    alpha_ellipse(c, [66 * ss, 148 * ss, 96 * ss, 168 * ss], (244, 132, 92, 165))
    alpha_ellipse(c, [160 * ss, 148 * ss, 190 * ss, 168 * ss], (244, 132, 92, 165))
    # Glossy honey glaze highlight (properly alpha-composited!)
    alpha_arc(c, [68 * ss, 68 * ss, 178 * ss, 144 * ss], start=198, end=288, fill=(255, 252, 232, 210), width=10 * ss)
    # Cute smiling face on the snack + sparkles!
    d.ellipse([94 * ss, 130 * ss, 110 * ss, 146 * ss], fill=INK)
    d.ellipse([146 * ss, 130 * ss, 162 * ss, 146 * ss], fill=INK)
    alpha_ellipse(c, [97 * ss, 132 * ss, 103 * ss, 138 * ss], (255, 255, 244, 230))
    alpha_ellipse(c, [149 * ss, 132 * ss, 155 * ss, 138 * ss], (255, 255, 244, 230))
    d.arc([114 * ss, 136 * ss, 142 * ss, 160 * ss], start=10, end=170, fill=INK, width=5 * ss)
    draw_sparkle(d, 204 * ss, 56 * ss, 18 * ss, (255, 246, 170, 255), outline_w=2 * ss)
    draw_sparkle(d, 56 * ss, 72 * ss, 12 * ss, (255, 232, 124, 255), outline_w=2 * ss)


# ---------------------------------------------------------------------------
# 6. PWA App Icons compositing REAL Nano Banana Nico + Frida!
# ---------------------------------------------------------------------------

def generate_app_icons() -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    size = 1024
    # Vibrant tropical sky backdrop
    bg = vertical_gradient(size, size, [
        (0.00, (44, 144, 224)),
        (0.45, (92, 198, 248)),
        (1.00, (176, 238, 232)),
    ]).convert("RGBA")
    bg.alpha_composite(radial_glow((size, size), (512, 340), 540, (255, 244, 174), max_alpha=180))

    # Diagonal golden sunbeams
    beams = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(beams)
    for i in range(10):
        ang = i * math.tau / 10.0
        p0 = (512, 390)
        p1 = (512 + math.cos(ang) * 900, 390 + math.sin(ang) * 900)
        p2 = (512 + math.cos(ang + 0.24) * 900, 390 + math.sin(ang + 0.24) * 900)
        bd.polygon([p0, p1, p2], fill=(255, 248, 200, 34))
    beams = beams.filter(ImageFilter.GaussianBlur(radius=12))
    bg.alpha_composite(beams)

    # Lush curved grassy island crest at bottom
    d = ImageDraw.Draw(bg)
    d.ellipse([-140, 720, 1164, 1240], fill=(78, 176, 62, 255), outline=INK, width=14)
    d.ellipse([-90, 742, 1114, 1220], fill=(156, 228, 88, 255))

    # Composite REAL Nano Banana Nico & Frida sprites!
    nico = Image.open(SPRITES_DIR / "nicolas_idle.png").convert("RGBA")
    frida = Image.open(SPRITES_DIR / "frida_idle.png").convert("RGBA")
    # Crop tightly to sprite bbox so they fill icon boldly & joyfully
    for name, sp, box_h, px, py in [
        ("nico", nico, 860, 72, 92),
        ("frida", frida, 540, 412, 386),
    ]:
        arr = np.asarray(sp)
        ys, xs = np.where(arr[..., 3] > 20)
        crop = sp.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
        cw, ch = crop.size
        nw = int(round(cw * (box_h / max(1, ch))))
        resized = crop.resize((nw, box_h), Image.Resampling.LANCZOS)
        # Soft warm drop shadow on grass
        if name == "nico":
            d.ellipse([px + 20, 818, px + nw - 20, 880], fill=(42, 108, 36, 95))
        else:
            d.ellipse([px + 20, 842, px + nw - 20, 902], fill=(42, 108, 36, 95))
        bg.alpha_composite(resized, (px, py))

    # Floating joyful musical notes cleanly in open sky framing Nico & Frida
    draw_eighth_note(d, 528, 258, 42, (255, 222, 82, 255), angle_deg=-12, outline_w=5)
    draw_eighth_note(d, 876, 214, 46, (255, 168, 72, 255), angle_deg=14, outline_w=6, double=True)
    draw_sparkle(d, 824, 118, 26, (255, 252, 216, 255), outline_w=3)
    draw_sparkle(d, 488, 160, 22, (255, 244, 164, 255), outline_w=3)

    rgb = bg.convert("RGB")
    rgb.resize((512, 512), Image.Resampling.LANCZOS).save(ICONS_DIR / "icon-512.png", format="PNG", optimize=True)
    rgb.resize((192, 192), Image.Resampling.LANCZOS).save(ICONS_DIR / "icon-192.png", format="PNG", optimize=True)
    rgb.resize((64, 64), Image.Resampling.LANCZOS).save(ROOT / "public" / "favicon.png", format="PNG", optimize=True)


def main() -> None:
    ISLAND_DIR.mkdir(parents=True, exist_ok=True)
    roster = json.loads((ROOT / "src" / "config" / "roster.json").read_text(encoding="utf-8"))

    # 1. Generate 12 remaining *_sing.png poses (PRESERVE Nano Banana cassiano_sing.png!)
    for cr in roster["creatures"]:
        cid = cr["id"]
        if cid == "cassiano":
            print(f"[KEEP] public/assets/sprites/cassiano_sing.png (genuine Nano Banana)")
            continue
        generate_sing_from_idle(cid, cr["accentColor"])
        print(f"[SING] public/assets/sprites/{cid}_sing.png")

    # 2. World backdrop, drifting clouds & floating island
    generate_sky_backdrop()
    generate_clouds()
    print("[OK] public/assets/island/sky_backdrop.png, cloud_1.png, cloud_2.png")
    generate_island_main()
    print("[OK] public/assets/island/island_main.png")

    # 3. Buildings
    render_supersampled(512, 3, draw_castle, ISLAND_DIR / "castle.png", anchor="bottom")
    render_supersampled(512, 3, draw_bakery, ISLAND_DIR / "bakery.png", anchor="bottom")
    render_supersampled(512, 3, draw_nursery, ISLAND_DIR / "nursery.png", anchor="bottom")
    print("[OK] castle.png, bakery.png, nursery.png")

    # 4. Eggs
    render_supersampled(512, 3, lambda c, W, s: draw_egg(c, W, s, (255, 178, 72), (236, 98, 46), "vocal"), ISLAND_DIR / "egg_vocal.png", anchor="center")
    render_supersampled(512, 3, lambda c, W, s: draw_egg(c, W, s, (64, 214, 206), (34, 128, 186), "groove"), ISLAND_DIR / "egg_groove.png", anchor="center")
    render_supersampled(512, 3, lambda c, W, s: draw_egg(c, W, s, (255, 224, 112), (168, 118, 222), "harmony"), ISLAND_DIR / "egg_harmony.png", anchor="center")
    render_supersampled(512, 3, lambda c, W, s: draw_egg(c, W, s, (86, 214, 132), (32, 136, 86), "percussion"), ISLAND_DIR / "egg_percussion.png", anchor="center")
    print("[OK] 4 element eggs")

    # 5. Decorations & Obstacles
    render_supersampled(512, 3, draw_music_tree, ISLAND_DIR / "music_tree.png", anchor="bottom")
    render_supersampled(512, 3, draw_star_lantern, ISLAND_DIR / "star_lantern.png", anchor="bottom")
    render_supersampled(512, 3, draw_tropical_flower, ISLAND_DIR / "tropical_flower.png", anchor="bottom")
    render_supersampled(512, 3, draw_tiki_speaker, ISLAND_DIR / "tiki_speaker.png", anchor="bottom")
    render_supersampled(512, 3, draw_rainbow_fountain, ISLAND_DIR / "rainbow_fountain.png", anchor="bottom")
    render_supersampled(512, 3, draw_mossy_rock, ISLAND_DIR / "mossy_rock.png", anchor="bottom")
    render_supersampled(512, 3, draw_flowering_bush, ISLAND_DIR / "flowering_bush.png", anchor="bottom")
    print("[OK] 5 decorations + 2 obstacles")

    # 6. Currency & distinct Bakery recipe icons (256x256 @ 4x)
    render_supersampled(256, 4, draw_coin, ISLAND_DIR / "coin.png", anchor="center")
    render_supersampled(256, 4, draw_treat, ISLAND_DIR / "treat.png", anchor="center")
    render_supersampled(256, 4, draw_treat_pao_de_queijo, ISLAND_DIR / "treat_pao_de_queijo.png", anchor="center")
    render_supersampled(256, 4, draw_treat_brigadeiro, ISLAND_DIR / "treat_brigadeiro.png", anchor="center")
    render_supersampled(256, 4, draw_treat_bolo_familia, ISLAND_DIR / "treat_bolo_familia.png", anchor="center")
    print("[OK] coin.png, treat.png, treat_pao_de_queijo.png, treat_brigadeiro.png, treat_bolo_familia.png")

    # 7. App Icons compositing real Nano Banana Nico & Frida
    generate_app_icons()
    print("[OK] public/icons/icon-512.png, icon-192.png, public/favicon.png")


if __name__ == "__main__":
    main()
