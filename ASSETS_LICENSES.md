# Assets & Licenses — My Singing Nico

This document tracks provenance, licenses, and privacy rules for all fonts, libraries, visual art, and audio bundled with **My Singing Nico**.

## 1. Fonts (Self-Hosted)

All fonts are self-hosted locally in `public/assets/fonts/` and loaded via relative `./` URLs in `public/assets/fonts/fonts.css` (`font-display: swap`), with zero runtime requests to external font CDNs.

| Family | Weights | Subsets | Local Files | License | Upstream Source |
| --- | --- | --- | --- | --- | --- |
| **Fredoka** (variable) | 500–700 | `latin`, `latin-ext` | `public/assets/fonts/fredoka-latin.woff2`<br>`public/assets/fonts/fredoka-latin-ext.woff2` | SIL Open Font License 1.1 (OFL-1.1) | Google Fonts (`https://fonts.google.com/specimen/Fredoka`), v17 variable WOFF2:<br>- `https://fonts.gstatic.com/s/fredoka/v17/X7n64b87HvSqjb_WIi2yDCRwoQ_k7367_DWu89XgHPyh.woff2` (`latin`)<br>- `https://fonts.gstatic.com/s/fredoka/v17/X7n64b87HvSqjb_WIi2yDCRwoQ_k7367_DWg89XgHPyhRMw.woff2` (`latin-ext`) |
| **Nunito** (variable) | 500–800 | `latin`, `latin-ext` | `public/assets/fonts/nunito-latin.woff2`<br>`public/assets/fonts/nunito-latin-ext.woff2` | SIL Open Font License 1.1 (OFL-1.1) | Google Fonts (`https://fonts.google.com/specimen/Nunito`), v32 variable WOFF2:<br>- `https://fonts.gstatic.com/s/nunito/v32/XRXV3I6Li01BKofINeaBTMnFcQ.woff2` (`latin`)<br>- `https://fonts.gstatic.com/s/nunito/v32/XRXV3I6Li01BKofIO-aBTMnFcQIG.woff2` (`latin-ext`) |

- **Portuguese glyph coverage:** The `latin` subset (`U+0000-00FF`) includes accented Portuguese characters (`ã`, `õ`, `á`, `é`, `í`, `ó`, `ú`, `â`, `ê`, `ô`, `ç`, `à`, and uppercase equivalents), and `latin-ext` covers extended Latin diacritics.
- **Font license summary:** SIL OFL 1.1 permits free personal and commercial use, bundling, and self-hosting of unmodified fonts with attribution.

## 2. Core Open-Source Libraries

Versions recorded from `package-lock.json` (`package.json` uses compatible caret ranges).

| Package | Locked Version | License | Purpose |
| --- | --- | --- | --- |
| `phaser` | `4.3.0` | MIT | 2D island game engine & rendering canvas |
| `tone` | `15.1.22` | MIT | Web Audio clock (`Transport`), stem sync, and real-time harmony synths |
| `vite` | `6.4.6` | MIT | Dev server and static production bundler (`./dist`) |
| `typescript` | `5.9.3` | Apache-2.0 | Static type checking |

## 3. Original Generated Art Provenance

- **Tooling:** All character sprites, island world art, buildings, eggs, decorations, obstacles, currency icons, and app icons in `public/assets/sprites/`, `public/assets/island/`, `public/icons/`, and `public/favicon.png` are **original artwork generated using Nano Banana via Antigravity's `image-generator` subagent**, post-processed for clean RGBA transparency and alignment using `scripts/cutout_sprite.py`.
- **Likeness Reference:** The 13 musical family characters (`nicolas`, `cassiano`, `frida`, `isabella`, `hermes`, `lia`, `anselmo`, `erica`, `henrique`, `nicole`, `laura`, `helena`, `tita`) reference private local family photographs strictly for stylized cartoon monster likeness.
- **No Third-Party Game IP:** Zero copyrighted sprites, character designs, logos, textures, or assets from *My Singing Monsters* or any other third-party game are used or copied.

## 4. Original Synthesized Audio Provenance

- **Tooling:** All 13 musical stems (`public/assets/audio/stems/*.m4a`) and game SFX (`public/assets/audio/sfx/*.m4a`) are **original procedural audio synthesized locally** by `scripts/generate_audio.py` (NumPy + macOS `afconvert` AAC encoding) and layered at runtime with real-time **Tone.js** harmony/synthesis instruments.
- **No Copyrighted Audio:** Zero copyrighted songs, melodies, recordings, samples, or audio stems from *My Singing Monsters* or any commercial recording are included.

## 5. Private Local Family Media Policy

- All raw source photographs in `family_photos/` (including converted reference copies in `family_photos/_prepared/`), any optional personal vocal recordings in `family_audio/`, and local character briefing documents (`*.docx`) are **strictly gitignored** in `.gitignore`.
- Files inside `family_photos/` and `family_audio/` are **never copied into `public/` and never bundled into the `./dist` build output**. Only stylized, generated cartoon sprites and synthesized audio stems are shipped in the built application.
