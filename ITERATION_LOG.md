# My Singing Nico — Iteration Log

> Maintained by `@lead-engineer` (Coordinator) across engineering rounds.

## Phase 0 — Asset Inspection & Toolchain Setup (2026-12-28)

### Family Photo Inventory (`family_photos/` — 104 files, gitignored)
Selected clearest solo/front-facing portraits converted to `family_photos/_prepared/` (max 1024px JPEG via macOS `sips`) for all **13 family characters**:

| # | ID | Name | Role | Primary Reference | Visual Highlights |
| --- | --- | --- | --- | --- | --- |
| 1 | `nicolas` | Nico | The Star | `Nicolas 13.PNG` (+ `Nicolas 39.jpg`) | Curly dark-brown fade, bright eyes, big cheerful smile |
| 2 | `cassiano` | Cassiano | Dad / Pai | `Cassiano 72.jpg` | Salt-and-pepper beard & short faded hair, warm grin |
| 3 | `isabella` | Isabella | Stepmom / Boadrasta | `Isabella 8.PNG` | Long straight honey-blonde hair, pearl necklace, warm smile |
| 4 | `hermes` | Hermes | Grandpa / Avô | `Hermes 393.PNG` | Short silver-white hair, silver mustache & beard, jolly grin |
| 5 | `lia` | Lia | Grandma | `Lia 43.PNG` | Short silver-blonde bob, oversized dark sparkly glasses |
| 6 | `anselmo` | Anselmo | Grandpa | `Anselmo Bernardimjpg.jpg` | Neat grey-brown hair, rimless rectangular glasses |
| 7 | `erica` | Erica | Grandma | `Erica 1.jpg` (+ `Erica 35.PNG`) | Long wavy blonde-highlighted hair, layered gold necklaces |
| 8 | `henrique` | Henrique | Uncle / Tio | `Henrique 1.jpg` (+ `Henrique 5.PNG`) | Wavy dark hair, full dark beard, big jovial grin |
| 9 | `nicole` | Nicole | Aunt / Tia | `Nicole 1.PNG` | Sleek long dark hair, bright eyes, radiant dimpled smile |
| 10 | `laura` | Laura | Cousin / Prima | `Laura 3.PNG` (+ `Laura 52.jpg`) | Long straight dark-brown hair, sparkly choker + "L" pendant |
| 11 | `helena` | Helena | Cousin / Prima | `Helena 7.PNG` | Brown hair updo/ponytail, gap-toothed grin, cute earrings |
| 12 | `tita` | Tita | Great-Aunt / Tia-avó | `Tita 34.jpg` (+ `Tita 2.PNG`) | Ash-blonde shoulder-length hair, amber pendant necklace |
| 13 | `frida` | Frida | Family Dog (#13!) | `Frida Dog 1.HEIC` (+ `Frida 3.HEIC`) | Fluffy white & black Shih Tzu, floppy black ears, red tag |

### Family Audio Check (`family_audio/`)
- Currently empty (0 files).
- Audio engine will generate original synthesized multi-track stems for all 13 family members at **108 BPM, 4/4, 16-bar loop** with optional drop-in support for `family_audio/` clips later.

### Environment & Toolchain
- System lacked global `node`/`npm`/`PIL` (`x86_64`, macOS 15.8.3, `python3 3.9.6`, `/usr/bin/sips`, `/usr/bin/afconvert`).
- Installed portable **Node.js v22.14.0 (`darwin-x64`)** into gitignored `.tools/node/` and Python venv with `pillow` + `numpy` into `.tools/venv/`.
- Verified npm registry `phaser@4.3.0` (`latest`, bundled TS types) and `tone@15.1.22` (`latest`).

## Round 1 — Vertical Slice Lanes
- `@asset-scout`: `ASSETS_LICENSES.md`, `public/assets/fonts/*` (offline OFL `Fredoka` + `Nunito`)
- `@art-director`: `scripts/cutout_sprite.py`, `public/assets/sprites/*` (26 character sprites: 13 idle + 13 sing), `public/assets/island/*`, `public/icons/*`, `public/favicon.png`
- `@audio-engineer`: `src/audio/*`, `scripts/generate_audio.py`, `public/assets/audio/*` (13 stems + SFX + Tone.js Transport engine)
- `@gameplay-dev`: `src/game/*` (Phaser 4.3.0 scenes, drag-drop island grid, economy, nursery, bakery, persistence, `window.__DEBUG__`)
- `@ui-mobile-dev`: `src/ui/*`, `public/manifest.webmanifest`, `public/sw.js`, `capacitor.config.json`
- `@quality-judge` (after build): Read-only adversarial audit + screenshots at `1280×720`, `390×844`, `844×390`

### Round 1 Audit Result (`VERDICT: FAIL` — Raw `75.5/100`, Capped `60.0/100`)
- **Hard Blockers Caught:**
  1. Missing `cloud_1.png` & `cloud_2.png` loaded by `IslandScene.ts` → 2 Phaser console errors (`HTTP 200 text/html` SPA fallback).
  2. Resize camera bug (`applyCameraFraming(false)` kept desktop zoom `0.886` on `390×844` and `844×390`, cropping island).
  3. Modal-to-canvas pointer click-through (`IslandScene.ts` lacked `activeModal`/canvas-target guard; `UIController.ts` lacked `pointerdown`/`mousedown`/`touchstart` propagation stop).
- **Additional High-ROI Defects:**
  4. Giant overflowing `coinBubble` (`0.46` scale on 256px `coin.png` = `118px` over `56px` circle!) hiding Band Castle & Cassiano.
  5. Stagger overlap on `PLACEMENT_PADS` (`Lia` standing directly in front of `Cassiano`).
  6. Bakery recipes shared identical `treat.png`, misaligned `Bake` buttons, `390×844` Mixer control wrap, sparse grass plateau, Frida scale slightly high, quieter `helena.m4a`.
- **Verified Wins:** 13/13 roster + #13 Frida, 26/26 transparent 512×512 PNGs (0% white halos), 13/13 exact `35.556s` stems (`-1.28 dBFS` raw sum, zero clipping), `localStorage` persistence PASS, `0` overflow & `0` hitboxes `< 44×44 px` on mobile.

## Round 2 — High-ROI Upgrade Lanes
- `@art-director`: Add `cloud_1.png`, `cloud_2.png`; add 3 distinct Bakery icons (`treat_pao_de_queijo.png`, `treat_brigadeiro.png`, `treat_bolo_familia.png`); enrich `island_main.png` plateau & `castle.png`/`bakery.png`/`nursery.png` painterly depth.
- `@gameplay-dev`: Fix `applyCameraFraming` resize zoom snap for `390×844` & `844×390` + safe vertical centering; guard canvas pointer/wheel input on active modals & non-canvas targets; shrink `coinBubble` (`0.46→0.145`) & collect FX coin (`0.42→0.14`) inside compact glossy badge; re-space `PLACEMENT_PADS` amphitheater arc (zero face overlaps!); gently normalize Frida's visual render scale.
- `@ui-mobile-dev`: Stop pointer/mouse/touch/wheel propagation on DOM overlays & modals; align Bakery `Bake` buttons on one baseline (`margin-top: auto`); tighten `390×844` Band Mixer top control row; polish Splash hero sizing (Nico + Frida larger & livelier).
- `@audio-engineer`: Boost quieter `helena.m4a` (and balance `frida.m4a`/`tita.m4a`) while keeping 13-stem sum `< -1.2 dBFS` with zero clipping; polish Dance Party BPM transition & double-check `Tone.Meter` telemetry.
- `@coordinator` (`src/config/roster.json`): Point 3 Bakery recipes to the new distinct icon filenames.

### Round 2 Outcome (commit `9159228`)
- Fixed resize camera framing (`390×844` & `844×390` now frame full island), eliminated modal-to-canvas pointer click-through, replaced giant 118px coin bubbles with sleek 62×32 golden pills, staggered 20 amphitheater pads (zero overlaps), added `cloud_1.png`/`cloud_2.png` + 3 distinct Bakery treat icons + enriched meadow/buildings, aligned Bakery `Bake` buttons, tightened `390×844` Mixer 2-row controls, enlarged Splash Nico+Frida, balanced quieter audio stems (`helena` +3.82 dB, `tita` +2.22 dB, `frida` +2.02 dB; 13-stem sum `-1.39 dBFS`, `0` clipped samples), and added smooth Dance Party warmth filter.
- Root cause discovered during Round 2 browser QA: Round 1's Service Worker (`my-singing-nico-v1`) had cached `index.html` under `cloud_1.png`/`cloud_2.png`! Also spotted stuck `"NEXT BAR ♪"` badges behind coin pills & `"Band Castle"` label behind Nico's coin pill.

## Round 3 — Surgical Fixes, Live Telemetry & Final Verdict (commits `109eb09`, `b610bbc`)
- `@ui-mobile-dev`: Bumped `public/sw.js` to `my-singing-nico-v2` with `isHtmlContentType` cache-poison guard; added opt-in `?debug=1` live DOM telemetry overlay (`#msn-debug-telemetry`, completely absent during normal play).
- `@audio-engineer`: Added wall-clock fallback (`barMs + 250ms`) + unified `commitQueuedChannel()` so queued creatures commit reliably within 1 bar.
- `@gameplay-dev`: Reconciled `queuedForNextBar` against `soundEngine.getVoiceStatuses()` every `500ms`, stacked `queueBadge` 40px above `coinBubble`, moved `"Band Castle"` label above spire (`labelOffsetY: -124`), nudged Nico pad forward (`y: 526→544`).
- **Round 3 `@quality-judge` Final Result: `VERDICT: PASS` — `94.0 / 100`** (`0` Hard Blockers, `0` console errors, `0` wrong-MIME/404s, all 5 categories `>= 92.5%` of weight):
  - Visual Art, Family Likeness & Cutout Quality: **23.5 / 25** (94.0%)
  - Musicality, Tone.js Sync & Audio Polish: **23.5 / 25** (94.0%)
  - Core Gameplay Loop & Juice: **19.0 / 20** (95.0%)
  - Mobile UX, Touch HUD, Band Mixer & PWA: **18.5 / 20** (92.5%)
  - Technical Stability & Diagnostics: **9.5 / 10** (95.0%)
- **Art Provenance Note:** All `13/13 <id>_idle.png` sprites + `cassiano_sing.png` (`14/14`) are genuine Nano Banana generations from `family_photos/`. The remaining `12 <id>_sing.png` poses (smooth mesh-warped from each real Nano Banana idle sprite) and `public/assets/island/` paintings can optionally be upgraded with fresh Nano Banana renders once the 5h image quota resets.
- **Audio Caveat:** Numerical audio checks passed (`13/13` exact `35.556s`, `-1.39 dBFS` sum, `0` clipped); a quick human listen is still recommended before gifting to Nico.
