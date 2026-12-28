#!/usr/bin/env python3
"""
Anti-halo chroma-magenta cutout & sprite alignment pipeline for My Singing Nico.

Supports:
  - Border-connected flood-fill + chroma-distance keying in RGB/HSV against flat #FF00FF magenta
  - Magenta color-spill desaturation/neutralization on border fringe pixels (1-3 px)
  - Crisp 1px soft alpha feathering for clean hand-painted storybook outlines
  - Auto-trimming of empty transparent margins and deterministic canvas placement:
      * character: 512x512 RGBA, feet anchored ~92% down (bottom margin ~38px)
      * prop/building/egg: 512x512 RGBA, centered cleanly (or bottom-anchored when requested)
      * icon/currency: 256x256 RGBA, centered cleanly
      * island: 1600x1000 RGBA, centered cleanly
      * fullbleed: opaque resized PNG (e.g., sky_backdrop.png 1600x900, app icons)
  - Built-in verification reporting corner alpha, bbox, fill ratio, and residual magenta ratio.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
from PIL import Image, ImageFilter


def rgb_to_magenta_score(rgb: np.ndarray) -> np.ndarray:
    """
    Score how 'magenta/chroma-pink' each pixel is (0.0 = not magenta, 1.0 = pure #FF00FF).
    Combines Euclidean RGB closeness to (255,0,255) with green-channel suppression
    and red/blue dominance so warm skin tones, reds, purples, and dark ink outlines are safe.
    """
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)

    # Excess of both red and blue over green (strongest indicator of #FF00FF spill/bg)
    rb_min = np.minimum(r, b)
    magenta_excess = np.clip((rb_min - g) / 255.0, 0.0, 1.0)

    # How balanced red and blue are (prevents pure red or pure blue from scoring high)
    rb_diff = np.abs(r - b) / 255.0
    balance = np.clip(1.0 - rb_diff * 1.45, 0.0, 1.0)

    # Distance to canonical chroma magenta (255, 0, 255)
    dist = np.sqrt((255.0 - r) ** 2 + g ** 2 + (255.0 - b) ** 2) / 441.673
    dist_score = np.clip(1.0 - dist * 1.55, 0.0, 1.0)

    # Weighted composite; green must also be significantly below min(r, b)
    return np.maximum(dist_score, magenta_excess * balance * 1.15)


def estimate_bg_color(rgb: np.ndarray) -> np.ndarray:
    """Estimate actual studio backdrop RGB from the 4 corners + outer edge strip."""
    h, w, _ = rgb.shape
    pad = max(2, min(12, h // 40, w // 40))
    samples = np.concatenate([
        rgb[:pad, :, :].reshape(-1, 3),
        rgb[-pad:, :, :].reshape(-1, 3),
        rgb[:, :pad, :].reshape(-1, 3),
        rgb[:, -pad:, :].reshape(-1, 3),
    ], axis=0).astype(np.float32)
    return np.median(samples, axis=0)


def compute_bg_mask_floodfill(
    rgb: np.ndarray,
    bg_color: np.ndarray,
    strict_dist: float = 115.0,
    soft_dist: float = 165.0,
    magenta_mode: bool = True,
) -> np.ndarray:
    """
    Border-connected flood fill to isolate exterior background pixels without
    eating matching interior details (e.g., eyes, rosy cheeks, berries, flowers).
    """
    h, w, _ = rgb.shape
    rgb_f = rgb.astype(np.float32)

    # Color distance to estimated backdrop color
    diff = rgb_f - bg_color.reshape(1, 1, 3)
    dist = np.sqrt(np.sum(diff * diff, axis=2))

    # For magenta studio backdrops, also allow slightly darker shaded magenta near edges
    if magenta_mode:
        m_score = rgb_to_magenta_score(rgb)
        r = rgb_f[..., 0]
        g = rgb_f[..., 1]
        b = rgb_f[..., 2]
        rb_min = np.minimum(r, b)
        # Candidate exterior background: close to bg_color OR unmistakably chroma-magenta
        is_candidate = (
            (dist <= soft_dist)
            | ((m_score >= 0.48) & (g < rb_min - 28.0) & (np.abs(r - b) < 95.0))
            | ((rb_min - g > 65.0) & (np.abs(r - b) < 75.0) & (rb_min > 120.0))
        )
    else:
        is_candidate = dist <= strict_dist

    # BFS flood-fill from image border
    bg = np.zeros((h, w), dtype=bool)
    q = deque()

    for x in range(w):
        if is_candidate[0, x] and not bg[0, x]:
            bg[0, x] = True
            q.append((0, x))
        if is_candidate[h - 1, x] and not bg[h - 1, x]:
            bg[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if is_candidate[y, 0] and not bg[y, 0]:
            bg[y, 0] = True
            q.append((y, 0))
        if is_candidate[y, w - 1] and not bg[y, w - 1]:
            bg[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        if cy > 0 and not bg[cy - 1, cx] and is_candidate[cy - 1, cx]:
            bg[cy - 1, cx] = True
            q.append((cy - 1, cx))
        if cy + 1 < h and not bg[cy + 1, cx] and is_candidate[cy + 1, cx]:
            bg[cy + 1, cx] = True
            q.append((cy + 1, cx))
        if cx > 0 and not bg[cy, cx - 1] and is_candidate[cy, cx - 1]:
            bg[cy, cx - 1] = True
            q.append((cy, cx - 1))
        if cx + 1 < w and not bg[cy, cx + 1] and is_candidate[cy, cx + 1]:
            bg[cy, cx + 1] = True
            q.append((cy, cx + 1))

    return bg


def remove_interior_magenta_holes(rgb: np.ndarray, bg: np.ndarray) -> np.ndarray:
    """
    Remove enclosed bright chroma-magenta pockets (between arms, legs, hair strands,
    wing struts, handles) that flood-fill from the outer border could not reach.
    Uses a conservative threshold so outfits, pink cheeks, and flowers are preserved.
    """
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)
    rb_min = np.minimum(r, b)
    dist = np.sqrt((255.0 - r) ** 2 + g ** 2 + (255.0 - b) ** 2)

    pure_hole = (
        (dist < 92.0)
        | ((r > 185.0) & (b > 185.0) & (g < 75.0) & (np.abs(r - b) < 55.0))
        | ((rb_min - g > 130.0) & (np.abs(r - b) < 42.0) & (g < 95.0))
    )
    return bg | pure_hole


def dilate_bool(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    """Binary dilation using PIL MaxFilter (fast, no scipy needed)."""
    img = Image.fromarray((mask.astype(np.uint8)) * 255, mode="L")
    for _ in range(iterations):
        img = img.filter(ImageFilter.MaxFilter(3))
    return np.asarray(img) > 127


def despill_and_feather(rgb: np.ndarray, bg: np.ndarray) -> np.ndarray:
    """
    Convert RGB + background mask to clean anti-halo RGBA:
      - Smooth 1px edge alpha feathering using chroma score on boundary pixels
      - Desaturate / neutralize magenta color spill across 1-3px border fringe
    """
    h, w, _ = rgb.shape
    out_rgb = rgb.astype(np.float32).copy()
    alpha = np.where(bg, 0.0, 255.0).astype(np.float32)

    # Identify fringe bands near transparent background
    fringe_1 = dilate_bool(bg, 1) & (~bg)
    fringe_2 = dilate_bool(bg, 2) & (~bg)
    fringe_3 = dilate_bool(bg, 3) & (~bg)

    m_score = rgb_to_magenta_score(rgb)
    r = out_rgb[..., 0]
    g = out_rgb[..., 1]
    b = out_rgb[..., 2]
    rb_min = np.minimum(r, b)
    rb_avg = 0.5 * (r + b)

    # Softly fade strongly magenta-contaminated outer pixels
    soft_alpha_mask = fringe_1 & (m_score > 0.34)
    fade = np.clip((0.72 - m_score) / 0.38, 0.0, 1.0)
    alpha[soft_alpha_mask] = np.minimum(alpha[soft_alpha_mask], fade[soft_alpha_mask] * 255.0)

    # Second-pixel partial fade if heavily magenta
    soft_alpha_2 = fringe_2 & (~fringe_1) & (m_score > 0.50)
    fade2 = np.clip((0.82 - m_score) / 0.32, 0.0, 1.0)
    alpha[soft_alpha_2] = np.minimum(alpha[soft_alpha_2], fade2[soft_alpha_2] * 255.0)

    # Unmix / despill magenta reflection from 1-3px border pixels
    # When magenta spills onto dark ink outlines or skin, R & B jump above G.
    spill = np.clip(rb_min - g, 0.0, 255.0)
    despill_strength = np.zeros((h, w), dtype=np.float32)
    despill_strength[fringe_3] = 0.35
    despill_strength[fringe_2] = 0.68
    despill_strength[fringe_1] = 0.95

    # Only despill pixels where red & blue are reasonably balanced (magenta hue)
    balance = np.clip(1.0 - np.abs(r - b) / 110.0, 0.0, 1.0)
    amt = spill * despill_strength * balance

    # Pull red and blue down toward neutral luminance (and slightly recover ink darkness)
    is_dark_edge = fringe_2 & ((g < 90.0) & (spill > 20.0))
    out_rgb[..., 0] = np.clip(r - amt * 0.92, 0.0, 255.0)
    out_rgb[..., 2] = np.clip(b - amt * 0.92, 0.0, 255.0)

    # Darken faint leftover magenta halos on dark outline edges
    out_rgb[..., 0] = np.where(is_dark_edge, np.minimum(out_rgb[..., 0], g + 18.0), out_rgb[..., 0])
    out_rgb[..., 2] = np.where(is_dark_edge, np.minimum(out_rgb[..., 2], g + 18.0), out_rgb[..., 2])

    # Gentle 1px feather blur strictly on the boundary band
    alpha_u8 = np.clip(np.round(alpha), 0, 255).astype(np.uint8)
    alpha_img = Image.fromarray(alpha_u8, mode="L")
    alpha_blur = np.asarray(alpha_img.filter(ImageFilter.GaussianBlur(radius=0.75)), dtype=np.float32)
    edge_band = fringe_1 | (dilate_bool(~bg, 1) & bg)
    final_alpha = alpha.copy()
    final_alpha[edge_band] = np.minimum(alpha[edge_band], alpha_blur[edge_band])
    # Guarantee clean zero in true background
    final_alpha[bg] = 0.0
    # Zero out RGB in completely transparent pixels for optimal PNG compression and zero bleed
    transparent = final_alpha < 2.0
    final_alpha[transparent] = 0.0
    out_rgb[transparent] = 0.0

    # Also suppress faint pink tint where semi-transparent alpha is low
    low_alpha = (~transparent) & (final_alpha < 120.0) & (m_score > 0.25)
    luma = 0.299 * out_rgb[..., 0] + 0.587 * out_rgb[..., 1] + 0.114 * out_rgb[..., 2]
    out_rgb[..., 0] = np.where(low_alpha, np.minimum(out_rgb[..., 0], luma * 0.7), out_rgb[..., 0])
    out_rgb[..., 2] = np.where(low_alpha, np.minimum(out_rgb[..., 2], luma * 0.7), out_rgb[..., 2])

    # Clear unused variable warning
    _ = rb_avg

    rgba = np.dstack([
        np.clip(np.round(out_rgb), 0, 255).astype(np.uint8),
        np.clip(np.round(final_alpha), 0, 255).astype(np.uint8),
    ])
    return rgba


def remove_isolated_specks(rgba: np.ndarray, min_pixels: int = 24) -> np.ndarray:
    """Remove tiny stray dust specks left floating in transparency."""
    alpha = rgba[..., 3] > 20
    h, w = alpha.shape
    visited = np.zeros((h, w), dtype=bool)
    keep = np.zeros((h, w), dtype=bool)

    for y in range(h):
        for x in range(w):
            if alpha[y, x] and not visited[y, x]:
                comp = []
                q = deque([(y, x)])
                visited[y, x] = True
                while q:
                    cy, cx = q.popleft()
                    comp.append((cy, cx))
                    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and alpha[ny, nx] and not visited[ny, nx]:
                            visited[ny, nx] = True
                            q.append((ny, nx))
                if len(comp) >= min_pixels:
                    for cy, cx in comp:
                        keep[cy, cx] = True

    cleaned = rgba.copy()
    remove = ~keep
    cleaned[remove] = 0
    return cleaned


def trim_and_place(
    rgba_img: Image.Image,
    width: int,
    height: int,
    mode: str = "center",
    max_fill_w: float = 0.88,
    max_fill_h: float = 0.86,
    foot_anchor_ratio: float = 0.925,
) -> Image.Image:
    """
    Trim empty margins and place cleanly on a transparent RGBA canvas.
    Modes:
      - character: feet anchored at foot_anchor_ratio * height (~38px bottom margin at 512px)
      - bottom: bottom anchored at 0.93 * height (great for buildings, trees, rocks)
      - center: centered both horizontally and vertically (eggs, coins, treats, island)
    """
    arr = np.asarray(rgba_img)
    alpha = arr[..., 3]
    ys, xs = np.where(alpha > 16)
    if len(xs) == 0:
        raise ValueError("Image is completely empty after cutout!")

    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    cropped = rgba_img.crop((x0, y0, x1, y1))

    cw, ch = cropped.size
    target_w = int(round(width * max_fill_w))
    target_h = int(round(height * max_fill_h))
    scale = min(target_w / max(1, cw), target_h / max(1, ch))

    new_w = max(1, int(round(cw * scale)))
    new_h = max(1, int(round(ch * scale)))
    resized = cropped.resize((new_w, new_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    px = (width - new_w) // 2

    if mode == "character":
        foot_y = int(round(height * foot_anchor_ratio))
        py = max(8, foot_y - new_h)
    elif mode == "bottom":
        foot_y = int(round(height * 0.93))
        py = max(8, foot_y - new_h)
    else:
        py = (height - new_h) // 2

    canvas.paste(resized, (px, py), resized)
    return canvas


def fit_fullbleed(img: Image.Image, width: int, height: int) -> Image.Image:
    """Center-crop and resize an opaque image to fill exact target dimensions."""
    rgb = img.convert("RGB")
    sw, sh = rgb.size
    target_ratio = width / height
    src_ratio = sw / sh
    if src_ratio > target_ratio:
        crop_w = int(round(sh * target_ratio))
        left = (sw - crop_w) // 2
        rgb = rgb.crop((left, 0, left + crop_w, sh))
    else:
        crop_h = int(round(sw / target_ratio))
        top = (sh - crop_h) // 2
        rgb = rgb.crop((0, top, sw, top + crop_h))
    return rgb.resize((width, height), Image.Resampling.LANCZOS)


def verify_sprite(img: Image.Image, expect_transparent: bool = True) -> Dict[str, object]:
    """Compute objective quality telemetry for a processed asset."""
    arr = np.asarray(img)
    h, w = arr.shape[:2]
    report: Dict[str, object] = {
        "mode": img.mode,
        "size": [w, h],
    }

    if not expect_transparent:
        report["ok"] = img.mode in ("RGB", "RGBA")
        return report

    if img.mode != "RGBA":
        report["ok"] = False
        report["error"] = f"Expected RGBA, got {img.mode}"
        return report

    alpha = arr[..., 3]
    corners = [int(alpha[0, 0]), int(alpha[0, w - 1]), int(alpha[h - 1, 0]), int(alpha[h - 1, w - 1])]
    ys, xs = np.where(alpha > 16)
    if len(xs) == 0:
        report["ok"] = False
        report["error"] = "Empty image"
        return report

    bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
    visible = alpha > 128
    vis_count = int(visible.sum())

    # Check residual bright chroma-magenta pixels among visible pixels
    m_score = rgb_to_magenta_score(arr[..., :3])
    r = arr[..., 0].astype(np.float32)
    g = arr[..., 1].astype(np.float32)
    b = arr[..., 2].astype(np.float32)
    hard_magenta = visible & (m_score > 0.72) & (g < 85.0) & (np.minimum(r, b) > 165.0)
    magenta_ratio = float(hard_magenta.sum()) / max(1, vis_count)

    # Check outer ring near edges for white sticker halo (only warn)
    border_vis = visible & (dilate_bool(~visible, 1))
    border_luma = (0.299 * r + 0.587 * g + 0.114 * b)
    border_sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    white_edge = border_vis & (border_luma > 235.0) & (border_sat < 22.0)
    white_edge_ratio = float(white_edge.sum()) / max(1, int(border_vis.sum()))

    bottom_margin = h - bbox[3]
    report.update({
        "corners_alpha": corners,
        "bbox": bbox,
        "bottom_margin": bottom_margin,
        "visible_ratio": round(vis_count / float(w * h), 3),
        "magenta_ratio": round(magenta_ratio, 5),
        "white_edge_ratio": round(white_edge_ratio, 3),
        "ok": (all(c == 0 for c in corners) and magenta_ratio < 0.008 and vis_count > 100),
    })
    return report


def process_file(
    src_path: Path,
    dst_path: Path,
    preset: str = "character",
    keep_holes: bool = False,
) -> Dict[str, object]:
    """Process one generated image according to preset."""
    presets: Dict[str, Tuple[int, int, str, float, float, bool]] = {
        # (width, height, mode, max_fill_w, max_fill_h, expect_transparent)
        "character": (512, 512, "character", 0.86, 0.84, True),
        "building": (512, 512, "bottom", 0.90, 0.88, True),
        "prop": (512, 512, "bottom", 0.84, 0.84, True),
        "egg": (512, 512, "center", 0.72, 0.80, True),
        "coin": (256, 256, "center", 0.86, 0.86, True),
        "island": (1600, 1000, "center", 0.96, 0.94, True),
        "sky": (1600, 900, "fullbleed", 1.0, 1.0, False),
        "icon512": (512, 512, "fullbleed", 1.0, 1.0, False),
        "icon192": (192, 192, "fullbleed", 1.0, 1.0, False),
        "favicon": (64, 64, "fullbleed", 1.0, 1.0, False),
    }
    if preset not in presets:
        raise ValueError(f"Unknown preset '{preset}'. Choose from: {list(presets)}")

    width, height, mode, max_w, max_h, expect_trans = presets[preset]
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.open(src_path)

    if mode == "fullbleed":
        out = fit_fullbleed(img, width, height)
        out.save(dst_path, format="PNG", optimize=True)
        return verify_sprite(out, expect_transparent=False)

    # Cutout pipeline for transparent assets
    rgba_in = img.convert("RGBA")
    rgb = np.asarray(rgba_in)[..., :3]
    in_alpha = np.asarray(rgba_in)[..., 3]

    # If the source already has real alpha transparency, respect it
    if int((in_alpha < 10).sum()) > (in_alpha.size * 0.08):
        cleaned = np.asarray(rgba_in).copy()
        cleaned[in_alpha < 12] = 0
        out_cut = Image.fromarray(cleaned, mode="RGBA")
    else:
        bg_color = estimate_bg_color(rgb)
        # Check if background is actually magenta-ish
        bg_m = float(rgb_to_magenta_score(bg_color.reshape(1, 1, 3))[0, 0])
        is_magenta = bg_m > 0.35 or (bg_color[0] > 160 and bg_color[2] > 160 and bg_color[1] < 110)
        bg_mask = compute_bg_mask_floodfill(rgb, bg_color, magenta_mode=is_magenta)
        if is_magenta and not keep_holes:
            bg_mask = remove_interior_magenta_holes(rgb, bg_mask)
        rgba = despill_and_feather(rgb, bg_mask)
        rgba = remove_isolated_specks(rgba, min_pixels=28)
        out_cut = Image.fromarray(rgba, mode="RGBA")

    final = trim_and_place(
        out_cut,
        width=width,
        height=height,
        mode=mode,
        max_fill_w=max_w,
        max_fill_h=max_h,
        foot_anchor_ratio=0.925,
    )
    final.save(dst_path, format="PNG", optimize=True)
    return verify_sprite(final, expect_transparent=expect_trans)


def verify_directory(directory: Path) -> int:
    """Verify all PNG files in a directory and print summary."""
    pngs = sorted(directory.rglob("*.png"))
    failures = 0
    for p in pngs:
        name = p.name
        is_opaque = (
            name == "sky_backdrop.png"
            or "icons/" in str(p).replace("\\", "/")
            or name == "favicon.png"
        )
        img = Image.open(p)
        rep = verify_sprite(img, expect_transparent=not is_opaque)
        status = "OK" if rep.get("ok") else "FAIL"
        if status == "FAIL":
            failures += 1
        print(f"[{status}] {p.relative_to(directory)} {json.dumps(rep)}")
    print(f"\nVerified {len(pngs)} PNG(s), {failures} failure(s).")
    return 1 if failures else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Cutout and verify My Singing Nico sprites.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cut = sub.add_parser("cut", help="Process a single generated image")
    p_cut.add_argument("src", type=Path)
    p_cut.add_argument("dst", type=Path)
    p_cut.add_argument("--preset", default="character")
    p_cut.add_argument("--keep-holes", action="store_true")

    p_batch = sub.add_parser("batch", help="Process JSON manifest list of {src, dst, preset}")
    p_batch.add_argument("manifest", type=Path)

    p_ver = sub.add_parser("verify", help="Verify all PNG assets inside a directory")
    p_ver.add_argument("directory", type=Path)

    args = parser.parse_args()
    if args.cmd == "cut":
        rep = process_file(args.src, args.dst, preset=args.preset, keep_holes=args.keep_holes)
        print(json.dumps(rep))
        sys.exit(0 if rep.get("ok") else 1)
    elif args.cmd == "batch":
        items = json.loads(args.manifest.read_text(encoding="utf-8"))
        failures = 0
        for item in items:
            rep = process_file(
                Path(item["src"]),
                Path(item["dst"]),
                preset=item.get("preset", "character"),
                keep_holes=bool(item.get("keep_holes", False)),
            )
            ok = bool(rep.get("ok"))
            if not ok:
                failures += 1
            print(f"[{'OK' if ok else 'FAIL'}] {item['dst']} {json.dumps(rep)}")
        sys.exit(1 if failures else 0)
    elif args.cmd == "verify":
        sys.exit(verify_directory(args.directory))


if __name__ == "__main__":
    main()
