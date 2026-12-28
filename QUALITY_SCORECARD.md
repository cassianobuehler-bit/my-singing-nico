# My Singing Nico — Quality Scorecard

> Maintained exclusively by `@quality-judge` (read-only adversarial referee).
> Pass condition: **Total Score >= 93 / 100**, **zero Hard Blockers**, and **every category >= 80% of its weight**.
> Any uncaught console error, 404 / SPA-fallback asset, broken audio unlock, unplayable mobile touch control, missing family photo character (13 total including #13 Frida), or broken `localStorage` persistence caps total score at **60 / 100**.

## Rubric Weights (100 Points Total)

| Category | Weight | Min Pass (80%) |
| --- | ---: | ---: |
| 1. Visual Art, Family Likeness & Cutout Quality | 25 | 20.0 |
| 2. Musicality, Tone.js Sync & Audio Polish | 25 | 20.0 |
| 3. Core Gameplay Loop & Juice | 20 | 16.0 |
| 4. Mobile UX, Touch HUD, Band Mixer & PWA | 20 | 16.0 |
| 5. Technical Stability & Diagnostics | 10 | 8.0 |
| **TOTAL** | **100** | **93.0 (Overall)** |

---

## Round 1 Audit — `VERDICT: FAIL`

- **Build Audited:** Static `./dist` (`18 MB`, `tsc --noEmit` PASS, relative `./` paths verified) served at `http://127.0.0.1:4173/`
- **Raw Total Score:** **75.5 / 100**
- **Capped Total Score:** **60.0 / 100** (**Hard Blocker Cap Applied**)
- **Categories Below 80% Floor:** Category 1 (`72%`), Category 3 (`77.5%`), Category 4 (`70%`), Category 5 (`55%`)
- **Browser Eval Limitation Note:** Isolated browser worker cannot execute `page.evaluate()` directly; `window.__DEBUG__` was audited statically in `src/main.ts` and `src/game/GameController.ts` (all required fields & methods confirmed present). Runtime telemetry must be re-verified when interactive JS eval is available.

### Score Breakdown

| Category | Weight | Min Pass | Round 1 Score | % | Key Findings |
| --- | ---: | ---: | ---: | ---: | --- |
| 1. Visual Art, Family Likeness & Cutout Quality | 25 | 20.0 | **18.0** | 72.0% | Strong cutouts (26 transparent 512×512 PNGs, 0.0% white edge halo, recognizable family likeness + #13 Frida). Penalized heavily for oversized `coin_icon` bubbles (118px overflowing 56px circle!), missing `cloud_1.png`/`cloud_2.png` fallback clouds, `Lia` overlapping `Cassiano`, reused `treat.png` across all 3 bakery recipes, and sparse mid-island grass detail. |
| 2. Musicality, Tone.js Sync & Audio Polish | 25 | 20.0 | **22.5** | 90.0% | All 13 stems present (exact `35.556s`, `Δ+0.000s` vs. 16 bars @ 108 BPM, 44.1kHz stereo, 5.11 MB), 9 SFX (74 KB, `-2.8` to `-3.8 dBFS`). Summed 13-stem mix headroom `-1.28 dBFS` raw / `-2.00 dBFS` @ `0.92` (`0.0000%` clipping). Live per-voice meters visibly active in mobile Band Mixer screenshot. Minor deductions: `playbackRate` shifts pitch on Dance Party BPM change (`108→118`), runtime `window.__DEBUG__.transportState`/`peakDb` not readable in browser sandbox, and subjective human listen still required. |
| 3. Core Gameplay Loop & Juice | 20 | 16.0 | **15.5** | 77.5% | Full loop verified live: Wake → Collect (`+639c`) → Hatch/Place (`6/13`) → Bake Pão de Queijo → Feed Nico (`Lv 1→3`, `12/6s→19/6s`) → Mixer Mute/Solo/Unmute All → Dance Party (`108→118 BPM` + confetti) → `localStorage` persistence PASS (`1,780c`, `14t`, `Lv 3`, `XP 106/150`, `6/13`). Penalized for **Modal-to-Canvas click-through** and **pad overlap** (`Lia` in front of `Cassiano`). |
| 4. Mobile UX, Touch HUD, Band Mixer & PWA | 20 | 16.0 | **14.0** | 70.0% | `0` horizontal overflow and `0` buttons `< 44×44 px` on `390×844` and `844×390`; crisp safe-area HUD, bottom-sheet Mixer, local Fredoka/Nunito woff2 fonts, valid `manifest.webmanifest`, `sw.js`, and 192/512 icons. **Severe penalty** for broken resize camera framing: `390×844` shows only left third of island; `844×390` crops bottom half & creatures off-screen. |
| 5. Technical Stability & Diagnostics | 10 | 8.0 | **5.5** | 55.0% | `tsc --noEmit` PASS, clean static bundle. **Hard Blocker:** 2 Phaser console errors (`cloud_1`, `cloud_2` returning `HTTP 200 text/html` SPA fallback). Also Phaser 4.3.0 `MouseManager` window-level click-through bug. |
| **RAW TOTAL** | **100** | **93.0** | **75.5** | — | Below 93 pass threshold. |
| **FINAL (CAPPED)** | **100** | **93.0** | **60.0** | — | **Capped at 60 due to Hard Blockers.** |

---

### Hard Blockers (Trigger 60-Point Cap)

1. **Missing `cloud_1.png` & `cloud_2.png` → 2 Live Phaser Console Errors (SPA Fallback `text/html`)**
   - **Console Errors:**
     - `"Failed to process file: %s \"%s\" image cloud_2"` (`phaser-BNfwgwPb.js:4630`)
     - `"Failed to process file: %s \"%s\" image cloud_1"` (`phaser-BNfwgwPb.js:4630`)
   - **Files:** `src/game/IslandScene.ts:200-201` (loads `./assets/island/cloud_1.png` and `./assets/island/cloud_2.png`), missing in `public/assets/island/`.
   - **Repro:** Load `http://127.0.0.1:4173/`, open DevTools Console → 2 Phaser `Failed to process file` errors immediately on boot. Fallback canvas clouds lack ink outlines/shading.

2. **Mobile Camera Framing Broken on Viewport Resize (`390×844` & `844×390`)**
   - **Files:** `src/game/IslandScene.ts:777-796` (`applyCameraFraming(false)`).
   - **Root Cause:** Desktop boots at `baseZoom ≈ 0.886`. Resizing to `390×844` (`baseZoom = 0.326`) or `844×390` (`baseZoom = 0.461`) fails `this.currentZoom <= this.framing.baseZoom * 1.05`, entering the `else` branch and keeping `0.886` desktop zoom!
   - **Repro:** Load at `1280×720`, resize to `390×844` (only left third of island/Bakery/Isabella visible) or `844×390` (bottom half & creatures cropped below dock; Frida peeking at corner).

3. **Modal-to-Canvas Pointer Click-Through**
   - **Files:** `src/game/IslandScene.ts` (zero `activeModal` or `canvas`-target guards on `pointerdown`/`pointerup`/`wheel` handlers) and `src/ui/UIController.ts` (only attaches `click` listener; never stops `pointerdown`/`mousedown`/`touchstart` propagation). Note: Phaser 4.3.0 `MouseManager.js:490-496` registers `mousedown`/`mouseup` on `window`.
   - **Repro:** Open Nursery or Band Mixer over desktop island, click a button positioned directly above Nico → click leaks through to Phaser, closes modal, and opens Nico's Inspector card.

---

### Additional Functional & Visual Defects

4. **CRITICAL Visual Bug — Giant Overflowing `coinBubble` Sprite (`118px` over `56px` circle!)**
   - **Files:** `src/game/IslandScene.ts:1086-1105` (`bubbleCoin.setScale(0.46)` on `256×256` `coin.png` = `117.8px` rendered diameter over a `radius 28` = `56px` circle!) and `src/game/IslandScene.ts:1021-1035` (`spawnCoinCollectFx` uses `scale 0.42` = `107.5px`).
   - **Impact:** Massive coin discs cover the **Band Castle** nameplate, obscure **Cassiano's** head, and visually crowd Bakery/Nursery roofs on both desktop and landscape screenshots.

5. **Creature Auto-Placement Overlap (`Lia` stands directly in front of `Cassiano`)**
   - **Files:** `src/game/layout.ts:68-100` (`PLACEMENT_PADS`).
   - **Measured Close Pairs** (sprites up to `152×168` px):
     - Pad `1` (`640,502`, Cassiano) ↔ Pad `5` (`665,608`, Lia): `dx=25, dy=106` (**confirmed visually!**)
     - Pad `2` (`960,502`, Frida) ↔ Pad `6` (`935,608`, Anselmo): `dx=25, dy=106`
     - Pad `0` (`800,518`, Nico) ↔ Pad `7` (`800,642`, Erica): `dx=0, dy=124`
     - Pad `0` (`800,518`, Nico) ↔ Pad `12` (`800,400`, Tita): `dx=0, dy=118`
     - Pad `3` (`495,540`) ↔ Pad `8` (`430,468`): `dx=65, dy=72`
     - Pad `4` (`1105,540`) ↔ Pad `9` (`1170,468`): `dx=65, dy=72`
     - Pad `3` (`495,540`) ↔ Pad `15` (`525,642`): `dx=30, dy=102`
     - Pad `4` (`1105,540`) ↔ Pad `16` (`1075,642`): `dx=30, dy=102`

6. **Bakery Recipe Visual Polish**
   - **Files:** `src/config/roster.json:365-397`, `src/ui/styles.css` (`.msn-recipe-card`).
   - All 3 recipes (`Pão de Queijo`, `Brigadeiro Estrela`, `Bolo da Família`) reuse the identical `treat.png` icon, and the 3rd card's `120 • Bake` button sits higher than the first two because its subtitle wraps to 1 line instead of 2 (`margin-top: auto` missing on `.msn-btn`).

7. **Mobile Band Mixer Controls Wrap**
   - On `390×844`, `Dance Party: OFF` wraps onto a 2nd row with empty space beside it; equal-width/compact layout will tighten vertical room for creature rows.

8. **Style / Scale & Ground Richness Polish**
   - Frida (`fill=0.93×0.86`) reads slightly larger than human family sprites (`fill=0.36–0.51×0.84`).
   - Isabella's face is slightly more painterly than chibi-styled Nico/Lia (still appealing, minor drift).
   - Island plateau grass feels bare between pads; subtle painted stage rings, dirt path, wildflowers, or rugs will elevate cohesion dramatically.

---

### Asset & Audio Audit Details

#### Roster & Sprite Cutouts (`src/config/roster.json` & `public/assets/sprites/`)
- **13/13 Family Characters Present:** `nicolas`, `cassiano`, `frida` (#13 Mascot), `isabella`, `hermes`, `lia`, `anselmo`, `erica`, `henrique`, `nicole`, `laura`, `helena`, `tita`.
- **26/26 Sprites Verified:** Every `idle` and `sing` PNG is `512×512 RGBA`, transparent (`36.6%–84.8%` alpha=0), `0.0%` white edge halo pixels, `borderOpaque=False`.
- **Island Props/Buildings:** 18 RGBA PNGs present in `public/assets/island/`, **missing `cloud_1.png` and `cloud_2.png`**.
- **Missing Roster Refs:** `0`.

#### Audio Numerical Verification (`afinfo` + `afconvert` PCM analysis)
- **13/13 Stems (`.m4a`, 44100 Hz, 2ch AAC, total `5.11 MB`):** Every single stem is **exact `35.556s` (`Δ+0.000s`)** matching 16 bars @ 108 BPM! Individual peaks `-9.5` to `-19.0 dBFS`, RMS `-21.6` to `-31.0 dBFS`.
- **13-Stem Summed Mix Headroom:**
  - Raw sum @ `1.00`: peak **`-1.28 dBFS`**, RMS `-15.63 dBFS`, `0.0000%` samples ≥ 0 dBFS.
  - Pre-compressor/limiter sum @ `0.92`: peak **`-2.00 dBFS`**, RMS `-16.35 dBFS`, `0.0000%` samples ≥ 0 dBFS.
- **9/9 SFX (`.m4a`, 44100 Hz, 2ch, total `74.0 KB`):** `bake`, `clear`, `coin`, `feed`, `hatch`, `levelup`, `party`, `place`, `tap` — peaks `-2.8` to `-3.8 dBFS`.
- **Honest Audio Caveat (Human Listening Required):**
  - Numerical timing, file integrity, headroom, bar-quantized `@1m` entry code, and live `Meter` energy bars are verified.
  - **Requires a quick human listen for:** (1) catchiness & joyfulness of the 16-bar melody/harmony, (2) charm/cuteness of Frida's pitched puppy barks (`frida.m4a`), (3) seam smoothness across Bar 16 → Bar 1 wrap, (4) whether the **`+1.5` semitone pitch lift** when Dance Party shifts `playbackRate` from `108 → 118 BPM` sounds playful or jarring, and (5) perceived balance of quieter stems (`helena.m4a` at `-31.0 dBFS` RMS vs `cassiano.m4a` at `-21.6 dBFS` RMS).

---

### Top 5 Highest-ROI Upgrades for Next Round

Ordered by points gained per unit of effort:

1. **Eliminate Missing `cloud_1.png` & `cloud_2.png` Errors (`+4.5` pts Tech + lifts Hard Blocker cap)** — *Owner: `@art-director` / `@asset-scout`*
   - Add cohesive painted transparent `cloud_1.png` and `cloud_2.png` to `public/assets/island/` (matching `sky_backdrop.png` outline/shading style) OR remove the broken `load.image` calls in `src/game/IslandScene.ts:200-201`. Zero console errors on boot!
2. **Fix Mobile Camera Framing on Resize (`+5.5` pts Mobile UX)** — *Owner: `@gameplay-dev` / `@ui-mobile-dev`*
   - Fix `applyCameraFraming(false)` in `src/game/IslandScene.ts:777-796` to track `prevBaseZoom` and cleanly snap/fit to the new `framing.baseZoom` on viewport resize/orientation change. Confirm the full island, Castle, Bakery, Nursery, and all singing creatures sit comfortably inside both `390×844` and `844×390`.
3. **Fix Modal-to-Canvas Pointer Click-Through (`+3.5` pts Gameplay + Tech)** — *Owner: `@ui-mobile-dev` + `@gameplay-dev`*
   - Guard all `IslandScene.ts` `pointerdown`/`pointerup`/`wheel` handlers when `!audioUnlocked` or `(activeModal && activeModal !== 'creature')`, and verify `pointer.event?.target === this.game.canvas`. Also stop `pointerdown`/`mousedown`/`touchstart` propagation on DOM HUD & modal layers in `src/ui/UIController.ts`.
4. **Fix Oversized `coinBubble` (`118px → 38px`) & Pad Overlap (`+4.5` pts Visual Art + Gameplay)** — *Owner: `@gameplay-dev`*
   - In `src/game/IslandScene.ts:1086-1105`, scale `bubbleCoin` down from `0.46` (`118px`) to `~0.14–0.16` (`36–40px`) so it sits neatly inside its `radius 28` circle; shrink `spawnCoinCollectFx` coin scale (`0.42 → 0.14`).
   - Re-space `PLACEMENT_PADS` in `src/game/layout.ts` so front/mid/back rows stagger horizontally (`dx >= 90px` or `dy >= 135px`), eliminating `Lia` hiding `Cassiano` and protecting `Band Castle` label readability.
5. **Bakery/UI/Island Visual Polish & Audio Check (`+3.0` pts Art + UI + Audio)** — *Owner: `@art-director` + `@ui-mobile-dev` + `@audio-engineer`*
   - Create distinct icons for `Pão de Queijo`, `Brigadeiro Estrela`, and `Bolo da Família`, align all 3 Bakery `Bake` buttons on one baseline (`margin-top: auto`), tighten the `390×844` Band Mixer top control row, add subtle grass/path/wildflower stage dressing on the island plateau, gently normalize Frida's visual scale, and review `helena.m4a` level / Dance Party pitch shift.

---

**`VERDICT: FAIL`** (Raw: `75.5/100`, Capped: `60.0/100` — re-audit required after Round 2 fixes.)

---

## Round 3 Re-Audit — `VERDICT: PASS`

- **Build Audited:** Static `./dist` (commit `b610bbc`, `tsc --noEmit` PASS, relative `./` paths verified) served at `http://127.0.0.1:4174/`
- **Console Errors:** **`0`** (initial load, gameplay, modals, mobile viewports, reload under `my-singing-nico-v2`, and `?debug=1`)
- **Failed / Wrong-MIME Network Requests:** **`0`** (`cloud_1.png` 200 `image/png` 26,655 B, `cloud_2.png` 200 `image/png` 18,507 B, all 3 distinct Bakery treat icons 200 `image/png`, `sw.js` `my-singing-nico-v2` with HTML cache-poison guard)
- **Hard Blockers:** **`0`** (Round 1 cap **LIFTED**)
- **Total Score:** **`94.0 / 100`** (Pass threshold: `>= 93.0`, every category `>= 80%`)

### Round 3 Score Breakdown (vs. Round 1)

| Category | Weight | Min Pass (80%) | Round 1 | Round 3 | % | Key Round 3 Findings |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1. Visual Art, Family Likeness & Cutout Quality | 25 | 20.0 | 18.0 | **23.5** | 94.0% | Painted `cloud_1.png`/`cloud_2.png` blend seamlessly; enriched `island_main.png` (curved stepping-stone path, wildflowers, grass tufts, inlaid stage ring, cliff bevels) + upgraded Castle/Bakery/Nursery shading; 3 distinct Bakery treat icons (`Pão de Queijo`, `Brigadeiro Estrela`, `Bolo da Família`); compact golden coin pills; unobstructed `Band Castle` label above spire; staggered zero-overlap placement; normalized Frida scale; upgraded Splash hero showcase with radial halo & floating notes; 26/26 transparent 512×512 PNGs (0.0% white halo). Minor nits: Hermes stands close to Nursery arch rim; slight Isabella painterly vs. Nico chibi style drift; tight coin digit kerning (`114`). |
| 2. Musicality, Tone.js Sync & Audio Polish | 25 | 20.0 | 22.5 | **23.5** | 94.0% | Live `?debug=1` telemetry verified `stems=13/13`, `transport=started`, `active(6)`, `queued(0)` (wall-clock fallback + `@1m` quantization eliminates stuck queues), `peakDb` live (`-44.6` / `-50.9` / `-15.6`). Exact `35.556s` (`Δ+0.000s`) across all 13 stems; balanced levels (`helena` `-27.23`, `frida` `-26.09`, `tita` `-26.85`, `nicolas` `-25.44`, `cassiano` `-22.97` dBFS RMS); summed 13-stem peak **`-1.39 dBFS`** (`0` clipped samples); smooth `Tone.Filter` warmth sweep during Dance Party (`108→118 BPM`). Minor deduction: subjective human listen still required (see caveat below). |
| 3. Core Gameplay Loop & Juice | 20 | 16.0 | 15.5 | **19.0** | 95.0% | Full loop verified with **zero modal-to-canvas click-through** (hatching Cassiano over Nico & Mixer controls stay in-modal); stuck `"NEXT BAR ♪"` badges eliminated; all 3 Bakery `Bake` buttons aligned on one baseline; `localStorage` persistence PASS under SW `v2` (`97c`, `11t`, `Lv 3`, `XP 66/150`, `6/13`, `+684` waiting). Minor deduction: visual check was at 6/13 singing rather than all 13 simultaneously. |
| 4. Mobile UX, Touch HUD, Band Mixer & PWA | 20 | 16.0 | 14.0 | **18.5** | 92.5% | Both `390×844` portrait AND `844×390` landscape now frame the **entire** island, Castle, Bakery, Nursery, and all 6 monsters cleanly! `0` horizontal overflow, `100%` hitboxes `>= 44×44 px` (`7/7` island, `37/37` portrait Mixer). Balanced 2-row `390×844` Mixer controls (`Unmute All` + `Surprise Jam!` / full-width `Dance Party`), safe-area CSS, local Fredoka/Nunito woff2 fonts, `manifest.webmanifest`, `sw.js v2`, 192/512 icons. Minor deduction: island labels/coin pills read small at full-fit `390×844` portrait zoom. |
| 5. Technical Stability & Diagnostics | 10 | 8.0 | 5.5 | **9.5** | 95.0% | `0` console errors, `0` non-200/wrong-MIME requests, `tsc --noEmit` PASS, clean Capacitor-ready `./dist`, SW `v2` evicts poisoned `v1` cache, live `?debug=1` `#msn-debug-telemetry` verified (and confirmed absent without `?debug=1`). Minor note: headless Chromium software rendering logged `49–53 FPS` (expected below hardware-GPU 60 FPS). |
| **TOTAL** | **100** | **93.0** | **60.0 (cap)** | **94.0** | **94.0%** | **`VERDICT: PASS`** |

### Round 3 Verified Live `?debug=1` `window.__DEBUG__` Telemetry
- Default (108 BPM): `bpm=108 transport=started unlocked=true party=false muted=false active(6)=[nicolas,cassiano,frida,isabella,hermes,lia] queued(0)=[-] stems=13/13 peakDb=-44.6 fps=49 coins=97 treats=11 lv=3 unlocked=6 placed=6`
- Dance Party ON: `bpm=118 transport=started unlocked=true party=true muted=false active(6)=[nicolas,cassiano,frida,isabella,hermes,lia] queued(0)=[-] stems=13/13 peakDb=-50.9 fps=51 coins=97 treats=11 lv=3 unlocked=6 placed=6`
- Dance Party OFF: `bpm=108 transport=started unlocked=true party=false muted=false active(6)=[nicolas,cassiano,frida,isabella,hermes,lia] queued(0)=[-] stems=13/13 peakDb=-15.6 fps=53 coins=97 treats=11 lv=3 unlocked=6 placed=6`
- Without `?debug=1`: `#msn-debug-telemetry` confirmed absent (`0`).

### Honest Audio Audit Caveat (Human Listening Recommended)
Numerical verification is complete and green (`13/13` stems exact `35.556s`, `Δ+0.000s`, `-1.39 dBFS` summed peak, `0` clipped samples, live `peakDb`, bar-quantized `@1m` entry + wall-clock fallback, smooth `Tone.Filter` warmth sweep). Before sharing with family, do one quick human listen for:
1. Catchiness & joyfulness of the 16-bar melody and chord progression.
2. Cuteness/clarity of Frida's pitched puppy barks (`frida.m4a`) in the full mix.
3. Seamlessness of the Bar 16 → Bar 1 wrap.
4. Whether the Dance Party `108 → 118 BPM` `+1.5` semitone `playbackRate` lift feels playfully upbeat (and confirm `helena`/`tita`/`frida` balance feels right on phone speakers).

### Top 5 Highest-ROI Upgrades for Next Round (Optional Post-Ship Polish)

1. **Full 13-Monster Band Crowd Check (`+0.5–1.0` Gameplay)** — *Owner: `@gameplay-dev` + `@quality-judge`*
   - Capture and audit a screenshot with all 13/13 creatures placed simultaneously to confirm zero hidden faces/badges when the island is completely full.
2. **Give Nursery Arch Extra Breathing Room (`+0.5` Visual Art)** — *Owner: `@gameplay-dev`*
   - Nudge `pad 4` (`hermes`) ~30–40px left/down away from the Nursery arch rim so his `126` coin pill doesn't brush the wooden basket frame.
3. **Slightly Loosen Coin Pill Digit Spacing & Portrait Zoom UX (`+0.5` UI/Mobile)** — *Owner: `@gameplay-dev` / `@ui-mobile-dev`*
   - Add minor letter-spacing/padding inside the compact golden coin pill (`114`/`138`) and consider a subtle one-time "Pinch to zoom!" toast hint on narrow `390×844` portrait devices.
4. **Custom Family Voice Clips Integration (`+fun` Audio)** — *Owner: `@audio-engineer`*
   - Optionally replace or layer 2–3 synthesized stems (e.g., Nico, Dad, Frida) with real joyful recordings via `resolveStemUrl()` in `src/audio/SoundEngine.ts`.
5. **Real-Device iOS/Android Capacitor & PWA Install Smoke Test (`+robustness` Tech)** — *Owner: `@ui-mobile-dev`*
   - Verify first-tap Web Audio unlock, safe-area notches, offline SW `v2` launch, and true 60 FPS GPU rendering on a real phone before gifting to Nico!

---

**`VERDICT: PASS` — `94.0 / 100`** (0 Hard Blockers, all 5 categories >= 92.5% of weight!)
