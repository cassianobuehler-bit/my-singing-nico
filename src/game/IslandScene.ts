import Phaser from 'phaser';
import stemEnvelopesData from '../config/stemEnvelopes.json';
import type {
  BeatEvent,
  CreatureConfig,
  GameStateSnapshot,
  ISoundEngine,
  PlacedCreature,
  PlacedDecoration,
  PlacedObstacle,
  RosterConfig,
  StemEnvelopesConfig,
} from '../types';
import {
  BUILDING_SPOTS,
  ISLAND_CENTER_X,
  ISLAND_CENTER_Y,
  ISLAND_VISUAL_HEIGHT,
  ISLAND_VISUAL_WIDTH,
  PLACEMENT_PADS,
  clampCameraScroll,
  computeCameraFraming,
  findNearestPad,
  getPad,
  type BuildingId,
  type CameraFraming,
} from './layout';

export interface IslandSceneCallbacks {
  getSnapshot(): GameStateSnapshot;
  onBuildingTap(building: BuildingId): void;
  onCreatureTap(id: string): void;
  onCreatureCollect(id: string): number;
  onCreatureMove(id: string, padIndex: number): boolean;
  onObstacleTap(uid: string): boolean;
}

interface CreatureVisual {
  id: string;
  cfg: CreatureConfig;
  container: Phaser.GameObjects.Container;
  shadow: Phaser.GameObjects.Ellipse;
  aura: Phaser.GameObjects.Ellipse;
  sprite: Phaser.GameObjects.Image;
  hitZone: Phaser.GameObjects.Zone;
  namePill: Phaser.GameObjects.Container;
  nameText: Phaser.GameObjects.Text;
  queueBadge: Phaser.GameObjects.Container;
  mutedBadge: Phaser.GameObjects.Container;
  coinBubble: Phaser.GameObjects.Container;
  coinLabel: Phaser.GameObjects.Text;
  padIndex: number;
  baseScale: number;
  displayHeight: number;
  level: number;
  muted: boolean;
  solo: boolean;
  queuedForNextBar: boolean;
  pendingCoins: number;
  smoothEnergy: number;
  onsetPulse: number;
  lastOnsetAtSec: number;
  singHoldSec: number;
  currentAngleDeg: number;
  bounceOffset: number;
  squashX: number;
  squashY: number;
  dragging: boolean;
  dragWorldX: number;
  dragWorldY: number;
  dragStartScreenX: number;
  dragStartScreenY: number;
  pointerDownId: number | null;
  didDrag: boolean;
  phaseOffset: number;
  hovered: boolean;
}

interface PropVisual {
  uid: string;
  kind: 'decoration' | 'obstacle';
  refId: string;
  padIndex: number;
  container: Phaser.GameObjects.Container;
  shadow: Phaser.GameObjects.Ellipse;
  sprite: Phaser.GameObjects.Image;
  labelPill?: Phaser.GameObjects.Container;
  baseScale: number;
  phaseOffset: number;
}

interface BuildingVisual {
  id: BuildingId;
  container: Phaser.GameObjects.Container;
  sprite: Phaser.GameObjects.Image;
  badge: Phaser.GameObjects.Container;
  badgeText: Phaser.GameObjects.Text;
  labelPill: Phaser.GameObjects.Container;
  baseScaleX: number;
  baseScaleY: number;
  pulse: number;
  hovered: boolean;
}

interface CloudVisual {
  obj: Phaser.GameObjects.GameObject;
  x: number;
  y: number;
  speed: number;
  scale: number;
  width: number;
}

const NOTE_GLYPHS = ['♪', '♫', '♬', '♩'];
const NOTE_COLORS = ['#ff6b6b', '#ffd166', '#2ec4b6', '#ff9f1c', '#a855f7', '#06d6a0', '#ff5d8f'];
const CONFETTI_COLORS = [0xff5d8f, 0xffd166, 0x2ec4b6, 0xff9f1c, 0x8338ec, 0x3a86ff, 0x06d6a0];

function parseHexColor(hex: string, fallback = 0xffd166): number {
  const cleaned = hex.replace('#', '');
  const n = Number.parseInt(cleaned, 16);
  return Number.isFinite(n) ? n : fallback;
}

function getLevelScale(level: number): number {
  return 1 + Math.min(9, Math.max(0, level - 1)) * 0.031; // 1.00 -> 1.28 at Lv 10
}

export class IslandScene extends Phaser.Scene {
  private readonly roster: RosterConfig;
  private readonly soundEngine: ISoundEngine;
  private readonly callbacks: IslandSceneCallbacks;

  private framing: CameraFraming;
  private missingAssets = new Set<string>();
  private sceneReady = false;

  // World layers
  private skyBg: Phaser.GameObjects.Image | Phaser.GameObjects.Rectangle | null = null;
  private partyTint: Phaser.GameObjects.Rectangle | null = null;
  private sunGlow: Phaser.GameObjects.Ellipse | null = null;
  private islandShadow: Phaser.GameObjects.Ellipse | null = null;
  private islandImage: Phaser.GameObjects.Image | null = null;
  private clouds: CloudVisual[] = [];
  private padRings = new Map<number, Phaser.GameObjects.Ellipse>();
  private padHighlightsVisible = false;
  private highlightedPadIndex: number | null = null;

  private buildings = new Map<BuildingId, BuildingVisual>();
  private creatureVisuals = new Map<string, CreatureVisual>();
  private propVisuals = new Map<string, PropVisual>();
  private fxLayer!: Phaser.GameObjects.Container;
  private padLayer!: Phaser.GameObjects.Container;
  private entityLayer!: Phaser.GameObjects.Container;

  // Camera pan/zoom state
  private currentZoom = 1;
  private targetZoom = 1;
  private lastBaseZoom = 0;
  private lastAspect = 0;
  private panning = false;
  private panStartX = 0;
  private panStartY = 0;
  private panCamStartX = 0;
  private panCamStartY = 0;

  // Animation & beat tracking
  private elapsedSec = 0;
  private islandBobY = 0;
  private lastBeatTime = 0;
  private beatCount = 0;
  private dancePartyActive = false;
  private danceConfettiAccum = 0;
  private unsubBeat: (() => void) | null = null;
  private unsubCommit: (() => void) | null = null;
  private activeDragCreatureId: string | null = null;
  private lastSnapshot: GameStateSnapshot | null = null;
  private badgeClock = 0;
  private lastSkyZoom = 0;
  private lastSkyW = 0;
  private lastSkyH = 0;
  private creatureById: Map<string, CreatureConfig>;
  private readonly stemEnvelopes: StemEnvelopesConfig = stemEnvelopesData as StemEnvelopesConfig;

  constructor(
    roster: RosterConfig,
    soundEngine: ISoundEngine,
    callbacks: IslandSceneCallbacks,
  ) {
    super({ key: 'IslandScene' });
    this.roster = roster;
    this.soundEngine = soundEngine;
    this.callbacks = callbacks;
    this.creatureById = new Map(roster.creatures.map((c) => [c.id, c]));
    this.framing = computeCameraFraming(1280, 720);
  }

  preload(): void {
    this.missingAssets.clear();

    this.load.on(Phaser.Loader.Events.FILE_LOAD_ERROR, (file: Phaser.Loader.File) => {
      if (file?.key) {
        this.missingAssets.add(file.key);
      }
    });

    // Sky & island environment
    this.load.image('sky_backdrop', './assets/island/sky_backdrop.png');
    this.load.image('island_main', './assets/island/island_main.png');
    this.load.image('cloud_1', './assets/island/cloud_1.png');
    this.load.image('cloud_2', './assets/island/cloud_2.png');
    this.load.image('coin_icon', './assets/island/coin.png');
    this.load.image('treat_icon', './assets/island/treat.png');

    // Buildings
    for (const spot of Object.values(BUILDING_SPOTS)) {
      this.load.image(spot.assetKey, `./${spot.assetPath}`);
    }

    // Creature idle & singing sprites
    for (const cfg of this.roster.creatures) {
      this.load.image(`${cfg.id}_idle`, `./${cfg.sprites.idle}`);
      this.load.image(`${cfg.id}_sing`, `./${cfg.sprites.sing}`);
    }

    // Decorations
    for (const dec of this.roster.decorations) {
      this.load.image(`dec_${dec.id}`, `./${dec.sprite}`);
    }

    // Obstacles
    for (const obs of this.roster.obstacles) {
      this.load.image(`obs_${obs.id}`, `./${obs.sprite}`);
    }
  }

  create(): void {
    if (this.missingAssets.size > 0) {
      console.warn(
        `[IslandScene] Using temporary fallback art for ${this.missingAssets.size} missing asset(s):`,
        Array.from(this.missingAssets).slice(0, 12).join(', '),
      );
    }

    this.ensureFallbackTextures();

    // Layer 1: Sky backdrop (fixed to camera/screen via scrollFactor 0)
    this.createSkyLayer();

    // Layer 2: Drifting painted clouds
    this.createCloudLayer();

    // Layer 3: Floating island shadow + main island art
    this.islandShadow = this.add.ellipse(
      ISLAND_CENTER_X,
      ISLAND_CENTER_Y + 292,
      820,
      96,
      0x185d87,
      0.22,
    );
    this.islandShadow.setDepth(5);

    this.islandImage = this.add.image(ISLAND_CENTER_X, ISLAND_CENTER_Y, 'island_main');
    this.fitImageContain(this.islandImage, ISLAND_VISUAL_WIDTH, ISLAND_VISUAL_HEIGHT);
    this.islandImage.setDepth(10);

    // Layer 4: Placement pads
    this.padLayer = this.add.container(0, 0);
    this.padLayer.setDepth(20);
    this.createPadRings();

    // Layer 5: Interactive Buildings & Y-sorted creatures/props
    this.entityLayer = this.add.container(0, 0);
    this.entityLayer.setDepth(30);
    this.createBuildings();

    // Layer 6: Floating FX (musical notes, coin pops, confetti)
    this.fxLayer = this.add.container(0, 0);
    this.fxLayer.setDepth(900);

    // Camera setup & resize listener
    this.applyCameraFraming(true);
    this.layoutSkyToViewport();
    this.scale.on(Phaser.Scale.Events.RESIZE, this.handleResize, this);
    this.setupCameraInput();

    // Beat & bar-commit audio listeners
    this.unsubBeat = this.soundEngine.onBeat((ev) => this.handleBeat(ev));
    this.unsubCommit = this.soundEngine.onQueueCommitted((id) => this.handleQueueCommitted(id));

    this.events.once(Phaser.Scenes.Events.SHUTDOWN, () => this.cleanup());
    this.events.once(Phaser.Scenes.Events.DESTROY, () => this.cleanup());

    this.sceneReady = true;

    // Initial state sync
    const snap = this.callbacks.getSnapshot();
    this.syncState(snap);
  }

  private ensureFallbackTextures(): void {
    // Only synthesize cheerful painted fallbacks for textures that failed to load
    const ensure = (key: string, w: number, h: number, draw: (ctx: CanvasRenderingContext2D) => void) => {
      if (this.textures.exists(key)) return;
      const tex = this.textures.createCanvas(key, w, h);
      if (!tex) return;
      const ctx = tex.getContext();
      draw(ctx);
      tex.refresh();
    };

    ensure('sky_backdrop', 1280, 720, (ctx) => {
      const grad = ctx.createLinearGradient(0, 0, 0, 720);
      grad.addColorStop(0, '#38a3f1');
      grad.addColorStop(0.52, '#7fd6ff');
      grad.addColorStop(1, '#d8f6ff');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, 1280, 720);

      // Soft warm sun disc
      const sun = ctx.createRadialGradient(220, 120, 10, 220, 120, 180);
      sun.addColorStop(0, 'rgba(255,250,210,0.95)');
      sun.addColorStop(0.4, 'rgba(255,228,125,0.45)');
      sun.addColorStop(1, 'rgba(255,228,125,0)');
      ctx.fillStyle = sun;
      ctx.fillRect(0, 0, 440, 340);
    });

    ensure('island_main', 1200, 660, (ctx) => {
      // Rocky underside
      ctx.fillStyle = '#8b5e3c';
      ctx.beginPath();
      ctx.moveTo(95, 290);
      ctx.bezierCurveTo(180, 560, 430, 635, 600, 630);
      ctx.bezierCurveTo(790, 625, 1020, 550, 1105, 290);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = '#a47148';
      ctx.beginPath();
      ctx.moveTo(155, 290);
      ctx.bezierCurveTo(250, 500, 470, 570, 600, 565);
      ctx.bezierCurveTo(740, 560, 940, 495, 1045, 290);
      ctx.closePath();
      ctx.fill();

      // Grass overhang rim
      ctx.fillStyle = '#38b000';
      ctx.beginPath();
      ctx.ellipse(600, 300, 520, 185, 0, 0, Math.PI * 2);
      ctx.fill();

      // Sunny top grass meadow
      const grass = ctx.createLinearGradient(0, 120, 0, 470);
      grass.addColorStop(0, '#9ef01a');
      grass.addColorStop(0.55, '#70e000');
      grass.addColorStop(1, '#38b000');
      ctx.fillStyle = grass;
      ctx.beginPath();
      ctx.ellipse(600, 282, 508, 174, 0, 0, Math.PI * 2);
      ctx.fill();

      // Cozy center path highlight
      ctx.fillStyle = 'rgba(255, 240, 165, 0.35)';
      ctx.beginPath();
      ctx.ellipse(600, 305, 240, 82, 0, 0, Math.PI * 2);
      ctx.fill();
    });

    ensure('cloud_1', 260, 110, (ctx) => {
      ctx.fillStyle = 'rgba(255,255,255,0.92)';
      ctx.beginPath();
      ctx.arc(85, 68, 34, 0, Math.PI * 2);
      ctx.arc(128, 52, 42, 0, Math.PI * 2);
      ctx.arc(178, 66, 32, 0, Math.PI * 2);
      ctx.roundRect(60, 62, 140, 34, 18);
      ctx.fill();
    });

    ensure('cloud_2', 220, 96, (ctx) => {
      ctx.fillStyle = 'rgba(255,255,255,0.88)';
      ctx.beginPath();
      ctx.arc(72, 60, 28, 0, Math.PI * 2);
      ctx.arc(112, 46, 36, 0, Math.PI * 2);
      ctx.arc(154, 60, 26, 0, Math.PI * 2);
      ctx.roundRect(50, 54, 122, 30, 16);
      ctx.fill();
    });

    ensure('coin_icon', 64, 64, (ctx) => {
      ctx.fillStyle = '#f59e0b';
      ctx.beginPath();
      ctx.arc(32, 32, 28, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#ffd166';
      ctx.beginPath();
      ctx.arc(32, 30, 23, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#b45309';
      ctx.font = 'bold 28px sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('♪', 32, 32);
    });

    ensure('treat_icon', 64, 64, (ctx) => {
      ctx.fillStyle = '#f4a261';
      ctx.beginPath();
      ctx.arc(32, 36, 20, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#ffccd5';
      ctx.beginPath();
      ctx.ellipse(32, 26, 18, 12, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#ff5d8f';
      ctx.beginPath();
      ctx.arc(32, 16, 6, 0, Math.PI * 2);
      ctx.fill();
    });

    // Buildings
    ensure('building_castle', 240, 220, (ctx) => {
      ctx.fillStyle = '#8b5e3c';
      ctx.fillRect(58, 92, 124, 108);
      ctx.fillStyle = '#f4e4c1';
      ctx.fillRect(66, 98, 108, 96);
      ctx.fillStyle = '#e76f51';
      ctx.beginPath();
      ctx.moveTo(48, 98);
      ctx.lineTo(120, 22);
      ctx.lineTo(192, 98);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = '#ffd166';
      ctx.beginPath();
      ctx.arc(120, 62, 14, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#6b4226';
      ctx.beginPath();
      ctx.roundRect(96, 134, 48, 60, [24, 24, 0, 0]);
      ctx.fill();
    });

    ensure('building_bakery', 180, 160, (ctx) => {
      ctx.fillStyle = '#ffe5b4';
      ctx.beginPath();
      ctx.roundRect(30, 64, 120, 82, 16);
      ctx.fill();
      ctx.fillStyle = '#ff7b00';
      ctx.beginPath();
      ctx.moveTo(18, 74);
      ctx.quadraticCurveTo(90, 8, 162, 74);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = '#8d5524';
      ctx.beginPath();
      ctx.roundRect(66, 98, 48, 48, [22, 22, 4, 4]);
      ctx.fill();
      ctx.fillStyle = '#ffd166';
      ctx.beginPath();
      ctx.arc(90, 118, 12, 0, Math.PI * 2);
      ctx.fill();
    });

    ensure('building_nursery', 180, 160, (ctx) => {
      ctx.fillStyle = '#d4a373';
      ctx.beginPath();
      ctx.ellipse(90, 124, 62, 24, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#fff5d6';
      ctx.beginPath();
      ctx.ellipse(90, 84, 34, 44, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#ff5d8f';
      ctx.beginPath();
      ctx.arc(78, 78, 8, 0, Math.PI * 2);
      ctx.arc(104, 92, 6, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#2ec4b6';
      ctx.beginPath();
      ctx.arc(100, 68, 7, 0, Math.PI * 2);
      ctx.fill();
    });

    // Creatures (cheerful distinct-color cartoon blob placeholders while art builds)
    for (const cfg of this.roster.creatures) {
      for (const pose of ['idle', 'sing'] as const) {
        const key = `${cfg.id}_${pose}`;
        ensure(key, 192, 220, (ctx) => {
          const isSing = pose === 'sing';
          const color = cfg.accentColor;
          // Feet
          ctx.fillStyle = '#5b3719';
          ctx.beginPath();
          ctx.ellipse(72, 192, 18, 12, 0, 0, Math.PI * 2);
          ctx.ellipse(120, 192, 18, 12, 0, 0, Math.PI * 2);
          ctx.fill();
          // Body
          ctx.fillStyle = color;
          ctx.strokeStyle = '#4a2b12';
          ctx.lineWidth = 6;
          ctx.beginPath();
          ctx.ellipse(96, isSing ? 116 : 124, 60, isSing ? 70 : 64, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          // Belly
          ctx.fillStyle = 'rgba(255,255,255,0.45)';
          ctx.beginPath();
          ctx.ellipse(96, 140, 36, 32, 0, 0, Math.PI * 2);
          ctx.fill();
          // Cute ears/antennae
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.arc(54, 66, 18, 0, Math.PI * 2);
          ctx.arc(138, 66, 18, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          // Eyes
          ctx.fillStyle = '#ffffff';
          ctx.beginPath();
          ctx.arc(76, 98, 13, 0, Math.PI * 2);
          ctx.arc(116, 98, 13, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = '#241715';
          ctx.beginPath();
          ctx.arc(78, 99, 6, 0, Math.PI * 2);
          ctx.arc(118, 99, 6, 0, Math.PI * 2);
          ctx.fill();
          // Mouth
          ctx.fillStyle = '#4a1b1b';
          if (isSing) {
            ctx.beginPath();
            ctx.ellipse(96, 128, 16, 14, 0, 0, Math.PI * 2);
            ctx.fill();
            ctx.fillStyle = '#ff6b6b';
            ctx.beginPath();
            ctx.arc(96, 135, 8, 0, Math.PI);
            ctx.fill();
          } else {
            ctx.strokeStyle = '#4a2b12';
            ctx.lineWidth = 4;
            ctx.beginPath();
            ctx.arc(96, 118, 16, 0.15 * Math.PI, 0.85 * Math.PI);
            ctx.stroke();
          }
          // Initial badge
          ctx.fillStyle = '#ffffff';
          ctx.font = 'bold 26px sans-serif';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText(cfg.name.slice(0, 2).toUpperCase(), 96, 162);
        });
      }
    }

    // Decorations
    for (const dec of this.roster.decorations) {
      ensure(`dec_${dec.id}`, 128, 128, (ctx) => {
        ctx.fillStyle = '#2a9d8f';
        ctx.fillRect(56, 72, 16, 40);
        ctx.fillStyle = dec.id === 'tropical_flower' ? '#ff5d8f' : dec.id === 'star_lantern' ? '#ffd166' : '#06d6a0';
        ctx.strokeStyle = '#4a2b12';
        ctx.lineWidth = 4;
        ctx.beginPath();
        ctx.arc(64, 52, 28, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#fff5b7';
        ctx.beginPath();
        ctx.arc(64, 52, 11, 0, Math.PI * 2);
        ctx.fill();
      });
    }

    // Obstacles
    for (const obs of this.roster.obstacles) {
      ensure(`obs_${obs.id}`, 128, 128, (ctx) => {
        ctx.fillStyle = obs.id === 'mossy_rock' ? '#7b8b8e' : '#3d9970';
        ctx.strokeStyle = '#3b2e2a';
        ctx.lineWidth = 5;
        ctx.beginPath();
        ctx.ellipse(64, 78, 42, 30, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = obs.id === 'mossy_rock' ? '#70e000' : '#ff6b6b';
        ctx.beginPath();
        ctx.arc(48, 66, 9, 0, Math.PI * 2);
        ctx.arc(78, 68, 7, 0, Math.PI * 2);
        ctx.fill();
      });
    }
  }

  private createSkyLayer(): void {
    const sky = this.add.image(0, 0, 'sky_backdrop');
    sky.setOrigin(0.5, 0.5);
    sky.setScrollFactor(0);
    sky.setDepth(-100);
    this.skyBg = sky;

    this.sunGlow = this.add.ellipse(260, 120, 420, 420, 0xfff3b0, 0.16);
    this.sunGlow.setScrollFactor(0);
    this.sunGlow.setDepth(-95);

    this.partyTint = this.add.rectangle(0, 0, 1600, 900, 0xff5d8f, 0);
    this.partyTint.setOrigin(0.5, 0.5);
    this.partyTint.setScrollFactor(0);
    this.partyTint.setDepth(-90);
    this.layoutSkyToViewport();
  }

  private layoutSkyToViewport(): void {
    const w = this.scale.width || 1280;
    const h = this.scale.height || 720;
    const z = Math.max(0.18, this.currentZoom || 1);
    const effW = w / z;
    const effH = h / z;
    const cx = w * 0.5;
    const cy = h * 0.5;

    this.lastSkyZoom = z;
    this.lastSkyW = w;
    this.lastSkyH = h;

    if (this.skyBg) {
      this.skyBg.setPosition(cx, cy);
      if (this.skyBg instanceof Phaser.GameObjects.Image) {
        const tex = this.skyBg.texture.getSourceImage();
        const tw = tex ? tex.width : 1280;
        const th = tex ? tex.height : 720;
        const coverScale = Math.max(effW / tw, effH / th) * 1.08;
        this.skyBg.setScale(coverScale);
      } else {
        this.skyBg.setSize(effW + 20, effH + 20);
      }
    }
    if (this.sunGlow) {
      this.sunGlow.setPosition(cx - effW * 0.3, cy - effH * 0.32);
      this.sunGlow.setScale(1 / z);
    }
    if (this.partyTint) {
      this.partyTint.setPosition(cx, cy);
      this.partyTint.setSize(effW + 60, effH + 60);
    }
  }

  private createCloudLayer(): void {
    const specs = [
      { key: 'cloud_1', x: 180, y: 150, scale: 0.92, speed: 13 },
      { key: 'cloud_2', x: 1220, y: 175, scale: 0.85, speed: 10 },
      { key: 'cloud_1', x: 640, y: 125, scale: 0.72, speed: 8 },
      { key: 'cloud_2', x: 1460, y: 540, scale: 1.0, speed: 11 },
      { key: 'cloud_1', x: 120, y: 615, scale: 0.95, speed: 9 },
      { key: 'cloud_2', x: 960, y: 745, scale: 0.82, speed: 12 },
    ];
    for (const s of specs) {
      const img = this.add.image(s.x, s.y, s.key);
      img.setScale(s.scale);
      img.setAlpha(s.y > 500 ? 0.74 : 0.82);
      img.setDepth(s.y > 500 ? 3 : -20);
      this.clouds.push({
        obj: img,
        x: s.x,
        y: s.y,
        speed: s.speed,
        scale: s.scale,
        width: img.displayWidth || 220,
      });
    }
  }

  private createPadRings(): void {
    for (const pad of PLACEMENT_PADS) {
      const ring = this.add.ellipse(pad.x, pad.y + 8, 92, 42, 0xfff8cc, 0.16);
      ring.setStrokeStyle(3, 0xfff3b0, 0.35);
      ring.setAlpha(0.08);
      this.padLayer.add(ring);
      this.padRings.set(pad.index, ring);
    }
  }

  private createBuildings(): void {
    for (const spot of Object.values(BUILDING_SPOTS)) {
      const container = this.add.container(spot.x, spot.y);
      const sprite = this.add.image(0, 0, spot.assetKey);
      this.fitImageContain(sprite, spot.width, spot.height);
      const baseScaleX = sprite.scaleX;
      const baseScaleY = sprite.scaleY;
      sprite.setOrigin(0.5, 0.86);
      sprite.setY(spot.height * 0.36);

      // Subtle contact shadow under building
      const shadow = this.add.ellipse(0, spot.height * 0.34, spot.width * 0.72, 26, 0x264b19, 0.24);
      container.add([shadow, sprite]);

      // Warm nameplate pill
      const labelText = this.add
        .text(0, 0, spot.label, {
          fontFamily: "'Fredoka', 'Nunito', sans-serif",
          fontSize: '20px',
          fontStyle: 'bold',
          color: '#fffdf5',
          stroke: '#5b3719',
          strokeThickness: 5,
        })
        .setOrigin(0.5, 0.5);
      const pillW = Math.max(106, labelText.width + 26);
      const pillBg = this.add.graphics();
      pillBg.fillStyle(0x5b3719, 0.78);
      pillBg.fillRoundedRect(-pillW / 2, -16, pillW, 32, 16);
      const labelPill = this.add.container(
        0,
        spot.labelOffsetY ?? spot.height * 0.43,
        [pillBg, labelText],
      );
      labelPill.setAlpha(0.92);
      container.add(labelPill);

      // Floating notification badge (egg ready / treat ready)
      const badgeCircle = this.add.circle(0, 0, 26, 0xff5d8f, 1);
      badgeCircle.setStrokeStyle(4, 0xffffff, 1);
      const badgeText = this.add
        .text(0, -1, '!', {
          fontFamily: "'Fredoka', 'Nunito', sans-serif",
          fontSize: '28px',
          fontStyle: 'bold',
          color: '#ffffff',
        })
        .setOrigin(0.5, 0.5);
      const badge = this.add.container(spot.width * 0.34, -spot.height * 0.32, [badgeCircle, badgeText]);
      badge.setVisible(false);
      container.add(badge);

      // Generous interactive hit area
      const hitZone = this.add.zone(0, -spot.height * 0.05, spot.width * 0.96, spot.height * 0.96);
      hitZone.setInteractive({ useHandCursor: true });
      hitZone.on('pointerover', () => {
        const bv = this.buildings.get(spot.id);
        if (bv) bv.hovered = true;
      });
      hitZone.on('pointerout', () => {
        const bv = this.buildings.get(spot.id);
        if (bv) bv.hovered = false;
      });
      hitZone.on('pointerdown', (pointer: Phaser.Input.Pointer) => {
        if (this.isCanvasInputBlocked(pointer)) return;
        pointer.event?.stopPropagation?.();
        const bv = this.buildings.get(spot.id);
        if (bv) bv.pulse = 1.0;
        this.spawnSparkleBurst(spot.x, spot.y - 20, 0xffd166, 6);
        this.callbacks.onBuildingTap(spot.id);
      });
      container.add(hitZone);

      this.entityLayer.add(container);
      this.buildings.set(spot.id, {
        id: spot.id,
        container,
        sprite,
        badge,
        badgeText,
        labelPill,
        baseScaleX,
        baseScaleY,
        pulse: 0,
        hovered: false,
      });
    }
  }

  private fitImageContain(img: Phaser.GameObjects.Image, maxW: number, maxH: number): number {
    const tex = img.texture.getSourceImage();
    const w = tex ? tex.width : maxW;
    const h = tex ? tex.height : maxH;
    const s = Math.min(maxW / Math.max(1, w), maxH / Math.max(1, h));
    img.setScale(s);
    return s;
  }

  private isCanvasInputBlocked(pointer?: Phaser.Input.Pointer): boolean {
    const snap = this.lastSnapshot;
    if (!snap || !snap.audioUnlocked) return true;
    if (snap.activeModal !== null && snap.activeModal !== 'creature') return true;
    const target = pointer?.event?.target as EventTarget | null | undefined;
    if (target && target !== this.game.canvas) return true;
    return false;
  }

  private handleResize(): void {
    this.applyCameraFraming(false);
    this.layoutSkyToViewport();
  }

  private applyCameraFraming(resetToBase: boolean): void {
    const w = this.scale.width || 1280;
    const h = this.scale.height || 720;
    const aspect = w / Math.max(1, h);
    const prevBaseZoom = this.lastBaseZoom;
    const prevAspect = this.lastAspect;

    this.framing = computeCameraFraming(w, h);
    this.lastBaseZoom = this.framing.baseZoom;
    this.lastAspect = aspect;

    const cam = this.cameras.main;
    const wasAtBase = prevBaseZoom <= 0 || this.currentZoom <= prevBaseZoom * 1.06;
    const orientationFlipped =
      prevAspect > 0 && Math.abs(Math.log(aspect / prevAspect)) > 0.22;

    if (resetToBase || wasAtBase || orientationFlipped) {
      this.currentZoom = this.framing.baseZoom;
      this.targetZoom = this.framing.baseZoom;
      cam.setZoom(this.currentZoom);
      cam.centerOn(this.framing.centerX, this.framing.centerY);
    } else {
      const rel = this.currentZoom / prevBaseZoom;
      const desired = this.framing.baseZoom * rel;
      this.currentZoom = Math.max(this.framing.minZoom, Math.min(this.framing.maxZoom, desired));
      this.targetZoom = this.currentZoom;
      const clamped = clampCameraScroll(
        cam.midPoint.x,
        cam.midPoint.y,
        this.currentZoom,
        this.framing,
      );
      cam.setZoom(this.currentZoom);
      cam.centerOn(clamped.x, clamped.y);
    }
  }

  private setupCameraInput(): void {
    this.input.on(
      'wheel',
      (
        pointer: Phaser.Input.Pointer,
        _objs: Phaser.GameObjects.GameObject[],
        _dx: number,
        dy: number,
      ) => {
        if (this.isCanvasInputBlocked(pointer)) return;
        const factor = dy > 0 ? 0.9 : 1.12;
        this.targetZoom = Math.max(
          this.framing.minZoom,
          Math.min(this.framing.maxZoom, this.targetZoom * factor),
        );
      },
    );

    this.input.on(
      'pointerdown',
      (pointer: Phaser.Input.Pointer, currentlyOver: Phaser.GameObjects.GameObject[]) => {
        if (this.isCanvasInputBlocked(pointer)) return;
        if (this.activeDragCreatureId || currentlyOver.length > 0) return;
        if (this.currentZoom > this.framing.baseZoom * 1.03) {
          this.panning = true;
          this.panStartX = pointer.x;
          this.panStartY = pointer.y;
          const cam = this.cameras.main;
          this.panCamStartX = cam.midPoint.x;
          this.panCamStartY = cam.midPoint.y;
        }
      },
    );

    this.input.on('pointermove', (pointer: Phaser.Input.Pointer) => {
      if (this.isCanvasInputBlocked(pointer)) {
        this.panning = false;
        return;
      }
      if (this.activeDragCreatureId) {
        const cv = this.creatureVisuals.get(this.activeDragCreatureId);
        if (cv && cv.pointerDownId === pointer.id) {
          this.handleCreaturePointerMove(cv, pointer);
        }
        return;
      }
      if (!this.panning || !pointer.isDown) return;
      const dx = (this.panStartX - pointer.x) / Math.max(0.2, this.currentZoom);
      const dy = (this.panStartY - pointer.y) / Math.max(0.2, this.currentZoom);
      const clamped = clampCameraScroll(
        this.panCamStartX + dx,
        this.panCamStartY + dy,
        this.currentZoom,
        this.framing,
      );
      this.cameras.main.centerOn(clamped.x, clamped.y);
    });

    this.input.on('pointerup', (pointer: Phaser.Input.Pointer) => {
      this.panning = false;
      if (this.activeDragCreatureId) {
        const cv = this.creatureVisuals.get(this.activeDragCreatureId);
        if (cv && cv.pointerDownId === pointer.id) {
          this.handleCreaturePointerUp(cv, pointer);
        }
      }
    });

    this.input.on('pointerupoutside', (pointer: Phaser.Input.Pointer) => {
      this.panning = false;
      if (this.activeDragCreatureId) {
        const cv = this.creatureVisuals.get(this.activeDragCreatureId);
        if (cv && cv.pointerDownId === pointer.id) {
          this.handleCreaturePointerUp(cv, pointer);
        }
      }
    });
  }

  public syncState(snap: GameStateSnapshot): void {
    this.lastSnapshot = snap;
    this.dancePartyActive = snap.danceParty;
    if (!this.sceneReady) return;

    // Abort any active drag cleanly if a full modal opens
    if (
      snap.activeModal !== null &&
      snap.activeModal !== 'creature' &&
      this.activeDragCreatureId
    ) {
      const cv = this.creatureVisuals.get(this.activeDragCreatureId);
      if (cv) {
        cv.dragging = false;
        cv.didDrag = false;
        cv.pointerDownId = null;
      }
      this.activeDragCreatureId = null;
      this.highlightedPadIndex = null;
      this.setPadHighlightsVisible(false);
    }

    // 1. Sync placed creatures
    const activeIds = new Set<string>();
    const hasSolo = snap.creatures.some((c) => !c.stored && c.solo);

    for (const c of snap.creatures) {
      if (c.stored) continue;
      activeIds.add(c.id);
      const existing = this.creatureVisuals.get(c.id);
      if (!existing) {
        const created = this.createCreatureVisual(c);
        if (created) {
          this.creatureVisuals.set(c.id, created);
          this.spawnPopIn(created);
        }
      } else {
        const leveledUp = c.level > existing.level;
        existing.level = c.level;
        existing.muted = c.muted;
        existing.solo = c.solo;
        existing.queuedForNextBar = Boolean(c.queuedForNextBar);
        existing.pendingCoins = Math.floor(c.pendingCoins);
        if (!existing.dragging && existing.padIndex !== c.padIndex) {
          existing.padIndex = c.padIndex;
          existing.squashX = 1.12;
          existing.squashY = 0.88;
        }
        const resting = c.muted || (hasSolo && !c.solo);
        existing.mutedBadge.setVisible(resting);
        if (resting) {
          existing.sprite.setTint(0xcad5e8);
          existing.sprite.setAlpha(0.86);
        } else {
          existing.sprite.clearTint();
          existing.sprite.setAlpha(1);
        }
        existing.queueBadge.setVisible(Boolean(c.queuedForNextBar));
        existing.nameText.setText(`${existing.cfg.name} Lv.${c.level}`);
        const showCoin = existing.pendingCoins >= 1;
        existing.coinBubble.setVisible(showCoin);
        if (showCoin) {
          existing.coinLabel.setText(`${existing.pendingCoins}`);
        }
        if (leveledUp) {
          const pad = getPad(existing.padIndex);
          this.spawnSparkleBurst(pad.x, pad.y - 60 + this.islandBobY, 0xffd166, 14);
          this.spawnFloatingText(pad.x, pad.y - 115 + this.islandBobY, `LV ${c.level}!`, '#ffd166');
        }
      }
    }

    // Remove creatures no longer placed
    for (const [id, cv] of this.creatureVisuals.entries()) {
      if (!activeIds.has(id)) {
        cv.container.destroy(true);
        this.creatureVisuals.delete(id);
      }
    }

    // 2. Sync decorations & obstacles
    const activePropUids = new Set<string>();
    for (const d of snap.decorations) {
      activePropUids.add(d.uid);
      if (!this.propVisuals.has(d.uid)) {
        const pv = this.createDecorationVisual(d);
        this.propVisuals.set(d.uid, pv);
        this.spawnPropPopIn(pv);
      }
    }
    for (const o of snap.obstacles) {
      activePropUids.add(o.uid);
      if (!this.propVisuals.has(o.uid)) {
        const pv = this.createObstacleVisual(o);
        this.propVisuals.set(o.uid, pv);
      }
    }
    for (const [uid, pv] of this.propVisuals.entries()) {
      if (!activePropUids.has(uid)) {
        const pad = getPad(pv.padIndex);
        this.spawnSparkleBurst(
          pad.x,
          pad.y - 24 + this.islandBobY,
          pv.kind === 'obstacle' ? 0x9ef01a : 0xffd166,
          10,
        );
        pv.container.destroy(true);
        this.propVisuals.delete(uid);
      }
    }

    this.updateBuildingBadges(snap);
  }

  public celebrateHatch(creatureId: string): void {
    if (!this.sceneReady) return;
    this.spawnConfettiBurst(ISLAND_CENTER_X, ISLAND_CENTER_Y - 120, 42);
    const cv = this.creatureVisuals.get(creatureId);
    if (cv) {
      const pad = getPad(cv.padIndex);
      this.spawnSparkleBurst(pad.x, pad.y - 50, parseHexColor(cv.cfg.accentColor), 18);
      this.spawnFloatingText(pad.x, pad.y - 135, 'NEW! ♪', '#fff5b7');
    }
  }

  public celebrateSurpriseJam(): void {
    if (!this.sceneReady) return;
    this.spawnConfettiBurst(ISLAND_CENTER_X, 260, 56);
    for (const cv of this.creatureVisuals.values()) {
      cv.singHoldSec = 1.6;
      cv.onsetPulse = 1.0;
      cv.bounceOffset = -18;
      cv.squashX = 0.9;
      cv.squashY = 1.12;
    }
  }

  public spawnCoinCollectFx(creatureId: string, amount: number): void {
    if (!this.sceneReady || amount <= 0) return;
    const cv = this.creatureVisuals.get(creatureId);
    const startX = cv ? getPad(cv.padIndex).x : ISLAND_CENTER_X;
    const startY = cv ? getPad(cv.padIndex).y - 95 + this.islandBobY : ISLAND_CENTER_Y;

    this.spawnFloatingText(startX, startY, `+${amount}`, '#ffe066');
    this.spawnSparkleBurst(startX, startY + 12, 0xffd166, 8);

    // Flying coin arc up toward HUD coin pill
    const coinCount = Math.min(5, Math.max(1, Math.ceil(amount / 10)));
    const targetX = ISLAND_CENTER_X - 360;
    const targetY = 120;
    for (let i = 0; i < coinCount; i += 1) {
      const coin = this.add.image(startX + (i - 1) * 14, startY, 'coin_icon');
      const coinStartScale = this.fitImageContain(coin, 36, 36);
      this.fxLayer.add(coin);
      this.tweens.add({
        targets: coin,
        x: targetX + (Math.random() - 0.5) * 40,
        y: targetY + (Math.random() - 0.5) * 30,
        scale: coinStartScale * 0.55,
        alpha: 0.2,
        duration: 540 + i * 70,
        ease: 'Back.easeIn',
        onComplete: () => coin.destroy(),
      });
    }
  }

  private createCreatureVisual(c: PlacedCreature): CreatureVisual | null {
    const cfg = this.creatureById.get(c.id);
    if (!cfg) return null;
    const pad = getPad(c.padIndex);

    const container = this.add.container(pad.x, pad.y);

    // Ground contact shadow
    const shadow = this.add.ellipse(0, 10, 96, 36, 0x264b19, 0.28);

    // Level golden glow ring
    const aura = this.add.ellipse(
      0,
      8,
      108,
      46,
      parseHexColor(cfg.accentColor, 0xffd166),
      c.level >= 2 ? 0.24 : 0.1,
    );
    aura.setStrokeStyle(3, parseHexColor(cfg.accentColor, 0xffd166), c.level >= 2 ? 0.72 : 0.3);

    // Creature sprite anchored at feet (normalize Frida pup scale beside humans)
    const sprite = this.add.image(0, 10, `${cfg.id}_idle`);
    const speciesMult = cfg.id === 'frida' ? 0.84 : 1.0;
    const baseScale = this.fitImageContain(sprite, 150 * speciesMult, 166 * speciesMult);
    sprite.setOrigin(0.5, 0.92);
    const displayHeight = sprite.displayHeight || 150 * speciesMult;

    // Name / level pill (shown on hover / touch selection)
    const nameText = this.add
      .text(0, 0, `${cfg.name} Lv.${c.level}`, {
        fontFamily: "'Fredoka', 'Nunito', sans-serif",
        fontSize: '18px',
        fontStyle: 'bold',
        color: '#fffdf5',
        stroke: '#5b3719',
        strokeThickness: 4,
      })
      .setOrigin(0.5, 0.5);
    const npBg = this.add.graphics();
    npBg.fillStyle(0x5b3719, 0.8);
    npBg.fillRoundedRect(-64, -14, 128, 28, 14);
    const namePill = this.add.container(0, 32, [npBg, nameText]);
    namePill.setAlpha(0);

    // "NEXT BAR ♪" queued badge
    const qBg = this.add.graphics();
    qBg.fillStyle(0xff9f1c, 0.96);
    qBg.lineStyle(3, 0xffffff, 1);
    qBg.fillRoundedRect(-64, -16, 128, 32, 16);
    qBg.strokeRoundedRect(-64, -16, 128, 32, 16);
    const qTxt = this.add
      .text(0, 0, 'NEXT BAR ♪', {
        fontFamily: "'Fredoka', 'Nunito', sans-serif",
        fontSize: '16px',
        fontStyle: 'bold',
        color: '#ffffff',
      })
      .setOrigin(0.5, 0.5);
    const queueBadge = this.add.container(0, -displayHeight - 16, [qBg, qTxt]);
    queueBadge.setVisible(Boolean(c.queuedForNextBar));

    // Muted pill
    const mCircle = this.add.circle(0, 0, 18, 0x475569, 0.92);
    mCircle.setStrokeStyle(3, 0xffffff, 0.95);
    const mTxt = this.add
      .text(0, 0, 'zZ', {
        fontFamily: "'Fredoka', 'Nunito', sans-serif",
        fontSize: '15px',
        fontStyle: 'bold',
        color: '#ffffff',
      })
      .setOrigin(0.5, 0.5);
    const mutedBadge = this.add.container(44, -displayHeight * 0.72, [mCircle, mTxt]);
    mutedBadge.setVisible(c.muted);

    // Sleek compact tappable coin bubble pill above monster head
    const bubbleBg = this.add.graphics();
    bubbleBg.fillStyle(0xfff9db, 0.96);
    bubbleBg.lineStyle(3, 0xf59e0b, 1);
    bubbleBg.fillRoundedRect(-31, -16, 62, 32, 16);
    bubbleBg.strokeRoundedRect(-31, -16, 62, 32, 16);
    const bubbleCoin = this.add.image(-14, 0, 'coin_icon');
    this.fitImageContain(bubbleCoin, 24, 24);
    const coinLabel = this.add
      .text(10, 0, `${Math.floor(c.pendingCoins)}`, {
        fontFamily: "'Fredoka', 'Nunito', sans-serif",
        fontSize: '15px',
        fontStyle: 'bold',
        color: '#7c2d12',
      })
      .setOrigin(0.5, 0.5);
    const coinBubble = this.add.container(
      0,
      -Math.min(168, displayHeight * 0.94) - 14,
      [bubbleBg, bubbleCoin, coinLabel],
    );
    coinBubble.setVisible(c.pendingCoins >= 1);
    coinBubble.setSize(70, 44);
    coinBubble.setInteractive({ useHandCursor: true });
    coinBubble.on('pointerdown', (pointer: Phaser.Input.Pointer) => {
      if (this.isCanvasInputBlocked(pointer)) return;
      pointer.event?.stopPropagation?.();
      const gained = this.callbacks.onCreatureCollect(c.id);
      if (gained > 0) {
        this.spawnCoinCollectFx(c.id, gained);
      }
    });

    // Generous touch-safe hitbox (>= 44x44 px even at portrait zoom!)
    const hitZone = this.add.zone(0, -displayHeight * 0.42, 138, 156);
    hitZone.setInteractive({ useHandCursor: true });

    // Place coinBubble AFTER hitZone so coin taps always take priority
    container.add([shadow, aura, sprite, namePill, queueBadge, mutedBadge, hitZone, coinBubble]);
    this.entityLayer.add(container);

    const cv: CreatureVisual = {
      id: c.id,
      cfg,
      container,
      shadow,
      aura,
      sprite,
      hitZone,
      namePill,
      nameText,
      queueBadge,
      mutedBadge,
      coinBubble,
      coinLabel,
      padIndex: c.padIndex,
      baseScale,
      displayHeight,
      level: c.level,
      muted: c.muted,
      solo: c.solo,
      queuedForNextBar: Boolean(c.queuedForNextBar),
      pendingCoins: Math.floor(c.pendingCoins),
      smoothEnergy: 0,
      onsetPulse: 0,
      lastOnsetAtSec: -10,
      singHoldSec: 0,
      currentAngleDeg: 0,
      bounceOffset: 0,
      squashX: 1,
      squashY: 1,
      dragging: false,
      dragWorldX: pad.x,
      dragWorldY: pad.y,
      dragStartScreenX: 0,
      dragStartScreenY: 0,
      pointerDownId: null,
      didDrag: false,
      phaseOffset: Math.random() * Math.PI * 2,
      hovered: false,
    };

    hitZone.on('pointerover', () => {
      cv.hovered = true;
    });
    hitZone.on('pointerout', () => {
      cv.hovered = false;
    });
    hitZone.on('pointerdown', (pointer: Phaser.Input.Pointer) => {
      if (this.isCanvasInputBlocked(pointer)) return;
      pointer.event?.stopPropagation?.();
      this.activeDragCreatureId = cv.id;
      cv.pointerDownId = pointer.id;
      cv.dragStartScreenX = pointer.x;
      cv.dragStartScreenY = pointer.y;
      cv.didDrag = false;
      cv.dragging = false;
    });

    return cv;
  }

  private handleCreaturePointerMove(cv: CreatureVisual, pointer: Phaser.Input.Pointer): void {
    const moveDist = Math.hypot(pointer.x - cv.dragStartScreenX, pointer.y - cv.dragStartScreenY);
    if (!cv.didDrag && moveDist >= 10) {
      cv.didDrag = true;
      cv.dragging = true;
      this.setPadHighlightsVisible(true);
    }
    if (cv.dragging) {
      const worldPt = this.cameras.main.getWorldPoint(pointer.x, pointer.y);
      cv.dragWorldX = worldPt.x;
      cv.dragWorldY = worldPt.y - this.islandBobY;
      const nearest = findNearestPad(cv.dragWorldX, cv.dragWorldY, 120);
      this.highlightedPadIndex = nearest ? nearest.index : null;
    }
  }

  private handleCreaturePointerUp(cv: CreatureVisual, pointer: Phaser.Input.Pointer): void {
    this.activeDragCreatureId = null;
    cv.pointerDownId = null;

    if (cv.didDrag && cv.dragging) {
      const worldPt = this.cameras.main.getWorldPoint(pointer.x, pointer.y);
      const targetPad = findNearestPad(worldPt.x, worldPt.y - this.islandBobY, 125);
      cv.dragging = false;
      cv.didDrag = false;
      this.highlightedPadIndex = null;
      this.setPadHighlightsVisible(false);

      if (targetPad && targetPad.index !== cv.padIndex) {
        const moved = this.callbacks.onCreatureMove(cv.id, targetPad.index);
        if (moved) {
          cv.padIndex = targetPad.index;
          cv.squashX = 1.18;
          cv.squashY = 0.84;
          this.spawnSparkleBurst(targetPad.x, targetPad.y - 12 + this.islandBobY, 0xfff3b0, 8);
        }
      }
      return;
    }

    // Clean tap! If monster has pending coins, collect them joyfully AND select creature
    this.setPadHighlightsVisible(false);
    this.highlightedPadIndex = null;
    cv.squashX = 1.14;
    cv.squashY = 0.88;
    cv.bounceOffset = -16;
    if (cv.pendingCoins >= 1) {
      const gained = this.callbacks.onCreatureCollect(cv.id);
      if (gained > 0) {
        this.spawnCoinCollectFx(cv.id, gained);
      }
    }
    this.callbacks.onCreatureTap(cv.id);
  }

  private setPadHighlightsVisible(visible: boolean): void {
    this.padHighlightsVisible = visible;
    for (const [idx, ring] of this.padRings.entries()) {
      if (!visible) {
        ring.setAlpha(0.08);
        ring.setScale(1);
        ring.setStrokeStyle(3, 0xfff3b0, 0.35);
      } else {
        ring.setAlpha(idx === this.highlightedPadIndex ? 0.95 : 0.45);
      }
    }
  }

  private createDecorationVisual(d: PlacedDecoration): PropVisual {
    const pad = getPad(d.padIndex);
    const container = this.add.container(pad.x, pad.y);
    const shadow = this.add.ellipse(0, 8, 74, 28, 0x264b19, 0.24);
    const sprite = this.add.image(0, 8, `dec_${d.decorationId}`);
    const baseScale = this.fitImageContain(sprite, 108, 118);
    sprite.setOrigin(0.5, 0.92);
    container.add([shadow, sprite]);
    this.entityLayer.add(container);

    return {
      uid: d.uid,
      kind: 'decoration',
      refId: d.decorationId,
      padIndex: d.padIndex,
      container,
      shadow,
      sprite,
      baseScale,
      phaseOffset: Math.random() * Math.PI * 2,
    };
  }

  private createObstacleVisual(o: PlacedObstacle): PropVisual {
    const pad = getPad(o.padIndex);
    const cfg = this.roster.obstacles.find((x) => x.id === o.obstacleId);
    const container = this.add.container(pad.x, pad.y);
    const shadow = this.add.ellipse(0, 10, 82, 30, 0x264b19, 0.26);
    const sprite = this.add.image(0, 10, `obs_${o.obstacleId}`);
    const baseScale = this.fitImageContain(sprite, 104, 102);
    sprite.setOrigin(0.5, 0.9);

    // Cute clear cost chip on obstacles
    const costLabel = this.add
      .text(0, 0, `${cfg?.clearCost ?? 20}g`, {
        fontFamily: "'Fredoka', 'Nunito', sans-serif",
        fontSize: '15px',
        fontStyle: 'bold',
        color: '#fff8cc',
        stroke: '#5b3719',
        strokeThickness: 4,
      })
      .setOrigin(0.5, 0.5);
    const pillBg = this.add.graphics();
    pillBg.fillStyle(0x5b3719, 0.72);
    pillBg.fillRoundedRect(-26, -12, 52, 24, 12);
    const labelPill = this.add.container(0, 20, [pillBg, costLabel]);

    const hitZone = this.add.zone(0, -28, 108, 108);
    hitZone.setInteractive({ useHandCursor: true });
    hitZone.on('pointerdown', (pointer: Phaser.Input.Pointer) => {
      if (this.isCanvasInputBlocked(pointer)) return;
      pointer.event?.stopPropagation?.();
      const cleared = this.callbacks.onObstacleTap(o.uid);
      if (cleared) {
        this.spawnFloatingText(
          pad.x,
          pad.y - 60 + this.islandBobY,
          `+${cfg?.xp ?? 20} XP`,
          '#9ef01a',
        );
      }
    });

    container.add([shadow, sprite, labelPill, hitZone]);
    this.entityLayer.add(container);

    return {
      uid: o.uid,
      kind: 'obstacle',
      refId: o.obstacleId,
      padIndex: o.padIndex,
      container,
      shadow,
      sprite,
      labelPill,
      baseScale,
      phaseOffset: Math.random() * Math.PI * 2,
    };
  }

  private spawnPopIn(cv: CreatureVisual): void {
    cv.squashX = 0.45;
    cv.squashY = 0.45;
    cv.bounceOffset = -45;
    const pad = getPad(cv.padIndex);
    this.spawnSparkleBurst(pad.x, pad.y - 45, parseHexColor(cv.cfg.accentColor), 12);
  }

  private spawnPropPopIn(pv: PropVisual): void {
    pv.sprite.setScale(pv.baseScale * 0.25);
    this.tweens.add({
      targets: pv.sprite,
      scale: pv.baseScale,
      duration: 360,
      ease: 'Back.easeOut',
    });
  }

  private handleBeat(ev: BeatEvent): void {
    this.lastBeatTime = performance.now();
    this.beatCount += 1;

    // Buildings pulse gently ONLY on bar downbeats (eliminates 7.2 Hz jitter!)
    if (ev.sixteenth === 0 && ev.beat === 0) {
      for (const bv of this.buildings.values()) {
        bv.pulse = Math.max(bv.pulse, 0.2);
      }
    }

    const snap = this.lastSnapshot;
    const hasSolo = snap ? snap.creatures.some((c) => !c.stored && c.solo) : false;
    const stepIndex = ev.stepIndex ?? ev.bar * 16 + ev.beat * 4 + ev.sixteenth;

    for (const cv of this.creatureVisuals.values()) {
      const resting = cv.muted || (hasSolo && !cv.solo);
      if (resting) continue;

      const energy = this.soundEngine.getVoiceEnergy(cv.id);
      const env = this.stemEnvelopes.creatures?.[cv.id];
      const hasOnsets = Boolean(env?.onsets && env.onsets.length > 0);
      const isOnset = hasOnsets
        ? env!.onsets.includes(stepIndex)
        : ev.sixteenth === 0 && energy > 0.2;

      // Hard 270ms anti-jitter cooldown between musical onset pulses
      if (isOnset && this.elapsedSec - cv.lastOnsetAtSec >= 0.27) {
        cv.onsetPulse = Math.min(1, 0.55 + energy * 0.55);
        cv.lastOnsetAtSec = this.elapsedSec;
      }

      // Floating musical note particles only on strong quarter beats while actively singing
      if (
        energy >= 0.22 &&
        ev.sixteenth === 0 &&
        (ev.beat === 0 || ev.beat === 2)
      ) {
        const pad = getPad(cv.padIndex);
        this.spawnMusicNote(
          pad.x + (Math.random() - 0.5) * 44,
          pad.y - cv.displayHeight * 0.78 + this.islandBobY,
          cv.cfg.accentColor,
        );
      }
    }
  }

  private handleQueueCommitted(creatureId: string): void {
    const cv = this.creatureVisuals.get(creatureId);
    if (!cv) return;
    cv.queuedForNextBar = false;
    cv.queueBadge.setVisible(false);
    cv.bounceOffset = -22;
    cv.squashX = 0.88;
    cv.squashY = 1.14;
    cv.onsetPulse = 1.0;
    cv.singHoldSec = 0.65;
    const pad = getPad(cv.padIndex);
    this.spawnSparkleBurst(pad.x, pad.y - 52 + this.islandBobY, 0xffd166, 14);
    this.spawnFloatingText(pad.x, pad.y - 128 + this.islandBobY, 'JOINED! ♪', '#fff5b7');
  }

  private spawnMusicNote(x: number, y: number, colorHex: string): void {
    const glyph = NOTE_GLYPHS[Math.floor(Math.random() * NOTE_GLYPHS.length)];
    const color =
      this.dancePartyActive
        ? NOTE_COLORS[Math.floor(Math.random() * NOTE_COLORS.length)]
        : colorHex;
    const txt = this.add
      .text(x, y, glyph, {
        fontFamily: "'Fredoka', 'Nunito', sans-serif",
        fontSize: `${26 + Math.floor(Math.random() * 12)}px`,
        fontStyle: 'bold',
        color,
        stroke: '#ffffff',
        strokeThickness: 4,
      })
      .setOrigin(0.5, 0.5);
    this.fxLayer.add(txt);
    this.tweens.add({
      targets: txt,
      x: x + (Math.random() - 0.5) * 62,
      y: y - 78 - Math.random() * 44,
      angle: (Math.random() - 0.5) * 34,
      alpha: 0,
      scale: 1.28,
      duration: 980,
      ease: 'Sine.easeOut',
      onComplete: () => txt.destroy(),
    });
  }

  private spawnFloatingText(x: number, y: number, text: string, color: string): void {
    const label = this.add
      .text(x, y, text, {
        fontFamily: "'Fredoka', 'Nunito', sans-serif",
        fontSize: '30px',
        fontStyle: 'bold',
        color,
        stroke: '#5b3719',
        strokeThickness: 6,
      })
      .setOrigin(0.5, 0.5);
    this.fxLayer.add(label);
    this.tweens.add({
      targets: label,
      y: y - 72,
      alpha: 0,
      scale: 1.18,
      duration: 1050,
      ease: 'Cubic.easeOut',
      onComplete: () => label.destroy(),
    });
  }

  private spawnSparkleBurst(x: number, y: number, color: number, count: number): void {
    for (let i = 0; i < count; i += 1) {
      const ang = (Math.PI * 2 * i) / count + Math.random() * 0.4;
      const dist = 36 + Math.random() * 68;
      const dot = this.add.circle(x, y, 5 + Math.random() * 5, color, 1);
      dot.setStrokeStyle(2, 0xffffff, 0.9);
      this.fxLayer.add(dot);
      this.tweens.add({
        targets: dot,
        x: x + Math.cos(ang) * dist,
        y: y + Math.sin(ang) * dist - 14,
        alpha: 0,
        scale: 0.25,
        duration: 540 + Math.random() * 240,
        ease: 'Quad.easeOut',
        onComplete: () => dot.destroy(),
      });
    }
  }

  private spawnConfettiBurst(x: number, y: number, count: number): void {
    for (let i = 0; i < count; i += 1) {
      const color = CONFETTI_COLORS[i % CONFETTI_COLORS.length];
      const rect = this.add.rectangle(
        x + (Math.random() - 0.5) * 420,
        y + (Math.random() - 0.5) * 140,
        10 + Math.random() * 7,
        6 + Math.random() * 6,
        color,
        1,
      );
      rect.setRotation(Math.random() * Math.PI);
      this.fxLayer.add(rect);
      this.tweens.add({
        targets: rect,
        x: rect.x + (Math.random() - 0.5) * 260,
        y: rect.y + 240 + Math.random() * 220,
        rotation: rect.rotation + (Math.random() - 0.5) * 10,
        alpha: 0,
        duration: 1200 + Math.random() * 700,
        ease: 'Quad.easeIn',
        onComplete: () => rect.destroy(),
      });
    }
  }

  private updateBuildingBadges(snap: GameStateSnapshot): void {
    const now = Date.now();
    const nurseryBv = this.buildings.get('nursery');
    if (nurseryBv) {
      const ready = Boolean(snap.nurseryEgg && now >= snap.nurseryEgg.readyAt);
      nurseryBv.badge.setVisible(ready);
      nurseryBv.badgeText.setText('★');
    }
    const bakeryBv = this.buildings.get('bakery');
    if (bakeryBv) {
      const readyCount = snap.bakeryOrders.filter((b) => now >= b.readyAt).length;
      bakeryBv.badge.setVisible(readyCount > 0);
      bakeryBv.badgeText.setText(readyCount > 1 ? `${readyCount}` : '!');
    }
  }

  update(_time: number, deltaMs: number): void {
    if (!this.sceneReady) return;
    const dt = Math.min(0.05, deltaMs / 1000);
    this.elapsedSec += dt;

    // Smooth camera zoom interpolation
    if (Math.abs(this.targetZoom - this.currentZoom) > 0.002) {
      this.currentZoom += (this.targetZoom - this.currentZoom) * Math.min(1, dt * 10);
      const cam = this.cameras.main;
      const clamped = clampCameraScroll(
        cam.midPoint.x,
        cam.midPoint.y,
        this.currentZoom,
        this.framing,
      );
      cam.setZoom(this.currentZoom);
      cam.centerOn(clamped.x, clamped.y);
    }

    // Keep sky backdrop covering full screen whenever zoom or viewport changes
    if (
      Math.abs(this.currentZoom - this.lastSkyZoom) > 0.002 ||
      (this.scale.width || 0) !== this.lastSkyW ||
      (this.scale.height || 0) !== this.lastSkyH
    ) {
      this.layoutSkyToViewport();
    }
    this.islandBobY = Math.sin(this.elapsedSec * 1.15) * 6.5;
    if (this.islandImage) {
      this.islandImage.y = ISLAND_CENTER_Y + this.islandBobY;
    }
    if (this.islandShadow) {
      const shadowScale = 1 - this.islandBobY * 0.008;
      this.islandShadow.setScale(shadowScale, shadowScale * 0.96);
    }
    this.padLayer.y = this.islandBobY;

    // Highlight active drop pad during drag
    if (this.padHighlightsVisible) {
      for (const [idx, ring] of this.padRings.entries()) {
        const isTarget = idx === this.highlightedPadIndex;
        const pulse = isTarget ? 1.16 + Math.sin(this.elapsedSec * 12) * 0.08 : 1;
        ring.setScale(pulse);
        ring.setAlpha(isTarget ? 0.95 : 0.4);
        ring.setStrokeStyle(isTarget ? 5 : 3, isTarget ? 0x2ec4b6 : 0xfff3b0, isTarget ? 1 : 0.55);
      }
    }

    // Clouds drift
    for (const c of this.clouds) {
      c.x += c.speed * dt;
      if (c.x > 1760) c.x = -180;
      (c.obj as Phaser.GameObjects.Image).x = c.x;
      (c.obj as Phaser.GameObjects.Image).y =
        c.y + Math.sin(this.elapsedSec * 0.55 + c.speed) * 4;
    }

    // Dance party sky pulse & continuous joyous confetti shower
    if (this.partyTint) {
      if (this.dancePartyActive) {
        const hue = (this.elapsedSec * 0.25) % 1;
        const col = Phaser.Display.Color.HSVToRGB(hue, 0.72, 1) as Phaser.Display.Color;
        this.partyTint.setFillStyle(col.color, 0.14 + Math.sin(this.elapsedSec * 5) * 0.05);
        this.danceConfettiAccum += dt;
        if (this.danceConfettiAccum >= 0.42) {
          this.danceConfettiAccum = 0;
          this.spawnConfettiBurst(ISLAND_CENTER_X, 120, 6);
        }
      } else {
        this.partyTint.setAlpha(0);
        this.danceConfettiAccum = 0;
      }
    }

    // Update buildings
    for (const bv of this.buildings.values()) {
      const spot = BUILDING_SPOTS[bv.id];
      bv.pulse = Math.max(0, bv.pulse - dt * 3.8);
      const hoverBoost = bv.hovered ? 1.05 : 1.0;
      const sx = bv.baseScaleX * hoverBoost * (1 + bv.pulse * 0.045);
      const sy = bv.baseScaleY * hoverBoost * (1 - bv.pulse * 0.032);
      bv.sprite.setScale(sx, sy);
      bv.container.setPosition(spot.x, spot.y + this.islandBobY);
      bv.container.setDepth(spot.y - 40);
      if (bv.badge.visible) {
        bv.badge.y = -spot.height * 0.32 + Math.sin(this.elapsedSec * 6.5) * 6;
      }
    }

    // Update decorations & obstacles
    for (const pv of this.propVisuals.values()) {
      const pad = getPad(pv.padIndex);
      pv.container.setPosition(pad.x, pad.y + this.islandBobY);
      pv.container.setDepth(pad.y);
      if (pv.kind === 'decoration') {
        const sway = Math.sin(this.elapsedSec * 2.4 + pv.phaseOffset) * (this.dancePartyActive ? 0.09 : 0.038);
        pv.sprite.setRotation(sway);
      }
    }

    // Update creatures with smooth, continuous, role-specific musical dances
    const hasSolo = this.lastSnapshot
      ? this.lastSnapshot.creatures.some((c) => !c.stored && c.solo)
      : false;
    const isTransportPlaying = this.soundEngine.getTransportState() === 'started';
    const songPos = this.soundEngine.getSongPosition();
    const beatPhase = songPos.running ? songPos.beatFloat : this.elapsedSec * 1.8;
    const partyMult = this.dancePartyActive ? 1.32 : 1.0;

    for (const cv of this.creatureVisuals.values()) {
      const pad = getPad(cv.padIndex);
      const resting = cv.muted || (hasSolo && !cv.solo);
      const rawEnergy = isTransportPlaying && !resting ? this.soundEngine.getVoiceEnergy(cv.id) : 0;

      // Smooth asymmetric energy follower & onset pulse decay
      const smoothRate = rawEnergy > cv.smoothEnergy ? 8.5 : 4.2;
      cv.smoothEnergy += (rawEnergy - cv.smoothEnergy) * Math.min(1, dt * smoothRate);
      cv.onsetPulse *= Math.exp(-dt * 5.2);

      // Smooth decay for one-shot pop-ins / tap bounces / queue joins
      cv.bounceOffset += (0 - cv.bounceOffset) * Math.min(1, dt * 8);
      cv.squashX += (1 - cv.squashX) * Math.min(1, dt * 8);
      cv.squashY += (1 - cv.squashY) * Math.min(1, dt * 8);

      // Pose hysteresis so idle <-> sing never flickers rapidly
      if (!resting && rawEnergy >= 0.16) {
        cv.singHoldSec = 0.42;
      } else {
        cv.singHoldSec = Math.max(0, cv.singHoldSec - dt);
      }
      const shouldSingPose = !resting && (cv.singHoldSec > 0 || rawEnergy >= 0.16);

      // Role-specific smooth dance motion curves (feet planted at origin 0.5, 0.92!)
      const intensity = resting ? 0 : Math.min(1.15, cv.smoothEnergy * 1.15) * partyMult;
      let danceLiftY = 0;
      let danceScaleX = 1;
      let danceScaleY = 1;
      let targetAngleDeg = 0;

      if (intensity < 0.06) {
        // Calm cozy breathing while resting, muted, or during silent bars
        const breath = Math.sin(this.elapsedSec * 2.2 + cv.phaseOffset);
        danceScaleX = 1 - breath * 0.012;
        danceScaleY = 1 + breath * 0.018;
      } else {
        const danceStyle = this.stemEnvelopes.creatures?.[cv.id]?.danceStyle ?? 'lead';
        switch (danceStyle) {
          case 'bass': {
            targetAngleDeg = Math.sin(beatPhase * Math.PI * 0.5) * 3.2 * intensity;
            const hop = Math.pow(Math.max(0, Math.sin(beatPhase * Math.PI)), 1.6);
            danceLiftY = -6.5 * hop * intensity;
            danceScaleY = 1 + (0.035 * hop - 0.025 * (1 - hop)) * intensity;
            danceScaleX = 1 + (-0.022 * hop + 0.02 * (1 - hop)) * intensity;
            break;
          }
          case 'pup': {
            targetAngleDeg = Math.sin(beatPhase * Math.PI) * 5.0 * intensity;
            const pupHop = Math.sin(Math.min(1, cv.onsetPulse) * Math.PI * 0.5);
            danceLiftY =
              (-12 * pupHop - 3 * Math.abs(Math.sin(beatPhase * Math.PI))) *
              Math.min(1.2, intensity + 0.2);
            danceScaleY = 1 + 0.055 * pupHop;
            danceScaleX = 1 - 0.035 * pupHop;
            break;
          }
          case 'percussion': {
            targetAngleDeg = Math.sin(beatPhase * Math.PI) * 3.6 * intensity;
            const acc =
              0.5 * Math.max(0, Math.sin(beatPhase * Math.PI)) + 0.5 * cv.onsetPulse;
            danceLiftY = -8.0 * acc * intensity;
            danceScaleY = 1 + 0.04 * acc * intensity;
            danceScaleX = 1 - 0.026 * acc * intensity;
            break;
          }
          case 'brass': {
            targetAngleDeg = Math.sin(beatPhase * Math.PI * 0.5 + 0.4) * 3.0 * intensity;
            const puff = 0.4 + 0.6 * cv.onsetPulse;
            danceLiftY = -6.0 * puff * intensity;
            danceScaleX = 1 + 0.038 * puff * intensity;
            danceScaleY = 1 + 0.032 * puff * intensity;
            break;
          }
          case 'harmony': {
            targetAngleDeg =
              Math.sin(beatPhase * Math.PI * 0.5 + cv.phaseOffset * 0.2) * 3.6 * intensity;
            const floatWave = 0.5 + 0.5 * Math.sin(beatPhase * Math.PI * 0.5);
            danceLiftY = -7.5 * floatWave * intensity;
            danceScaleY = 1 + 0.028 * floatWave * intensity;
            danceScaleX = 1 - 0.018 * floatWave * intensity;
            break;
          }
          case 'lead':
          default: {
            targetAngleDeg = Math.sin(beatPhase * Math.PI * 0.5) * 4.0 * intensity;
            const hop =
              Math.pow(Math.max(0, Math.sin(beatPhase * Math.PI)), 1.35) *
              (0.65 + 0.35 * cv.onsetPulse);
            danceLiftY = -10.5 * hop * intensity;
            // True squash-and-stretch (taller on jump arc, wider at cushion!)
            danceScaleY = 1 + (0.048 * hop - 0.022 * (1 - hop)) * intensity;
            danceScaleX = 1 + (-0.03 * hop + 0.018 * (1 - hop)) * intensity;
            break;
          }
        }
      }

      // Smooth angle lerp
      cv.currentAngleDeg += (targetAngleDeg - cv.currentAngleDeg) * Math.min(1, dt * 10);
      cv.sprite.setAngle(cv.dragging ? 0 : cv.currentAngleDeg);

      const lvScale = getLevelScale(cv.level);
      const dragLift = cv.dragging ? -30 : 0;
      const dragBoost = cv.dragging ? 1.12 : cv.hovered ? 1.05 : 1.0;

      cv.sprite.setScale(
        cv.baseScale * lvScale * cv.squashX * danceScaleX * dragBoost,
        cv.baseScale * lvScale * cv.squashY * danceScaleY * dragBoost,
      );
      cv.sprite.y = 10 + danceLiftY + cv.bounceOffset + dragLift;

      // Swap cleanly between idle and singing pose with hysteresis
      const desiredKey = shouldSingPose ? `${cv.id}_sing` : `${cv.id}_idle`;
      if (cv.sprite.texture.key !== desiredKey && this.textures.exists(desiredKey)) {
        cv.sprite.setTexture(desiredKey);
      }

      // Position container (follows island bob unless dragging)
      if (cv.dragging) {
        cv.container.setPosition(cv.dragWorldX, cv.dragWorldY + this.islandBobY);
        cv.container.setDepth(850);
        cv.shadow.setScale(1.18, 1.18);
        cv.shadow.setAlpha(0.18);
      } else {
        cv.container.setPosition(pad.x, pad.y + this.islandBobY);
        cv.container.setDepth(pad.y + 4);
        const hopShadow = Math.max(0.82, Math.min(1.06, 1 + (danceLiftY + cv.bounceOffset) * 0.008));
        cv.shadow.setScale(lvScale * hopShadow, lvScale * hopShadow);
        cv.shadow.setAlpha(0.28);
      }

      // Aura glow pulse with level & singing energy
      const auraScale = lvScale * (1 + (shouldSingPose ? 0.08 : 0.02) * (0.5 + cv.smoothEnergy));
      cv.aura.setScale(auraScale);
      cv.aura.setAlpha(
        resting
          ? 0.15
          : cv.level >= 2
            ? 0.55 + Math.sin(this.elapsedSec * 4 + cv.phaseOffset) * 0.2
            : 0.35,
      );

      // Gentle name pill fade on hover / drag
      const desiredLabelAlpha = cv.hovered || cv.dragging ? 1 : 0;
      cv.namePill.alpha += (desiredLabelAlpha - cv.namePill.alpha) * Math.min(1, dt * 12);

      // Bobbing coin bubble & queued badge (stacked cleanly so they never overlap)
      const bubbleAnchorY = -Math.min(176, cv.displayHeight * 0.94 * lvScale) - 14;
      if (cv.coinBubble.visible) {
        cv.coinBubble.y =
          bubbleAnchorY + Math.sin(this.elapsedSec * 4.6 + cv.phaseOffset) * 5;
      }
      if (cv.queueBadge.visible) {
        const stackOffset = cv.coinBubble.visible ? -40 : 0;
        cv.queueBadge.y =
          bubbleAnchorY +
          stackOffset +
          Math.sin(this.elapsedSec * 6.5 + cv.phaseOffset) * 4;
      }
    }

    // Y-sort all entity layer children cleanly
    this.entityLayer.sort('depth');

    // Periodically refresh ready badges (egg / bakery timers)
    this.badgeClock += dt;
    if (this.badgeClock >= 0.4 && this.lastSnapshot) {
      this.badgeClock = 0;
      this.updateBuildingBadges(this.lastSnapshot);
    }
  }

  private cleanup(): void {
    this.sceneReady = false;
    this.scale.off(Phaser.Scale.Events.RESIZE, this.handleResize, this);
    if (this.unsubBeat) {
      this.unsubBeat();
      this.unsubBeat = null;
    }
    if (this.unsubCommit) {
      this.unsubCommit();
      this.unsubCommit = null;
    }
  }
}
