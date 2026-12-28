import type {
  ActiveModal,
  BakeryOrder,
  CreatureConfig,
  DecorationConfig,
  GameStateSnapshot,
  NurseryEgg,
  ObstacleConfig,
  PlacedCreature,
  PlacedDecoration,
  PlacedObstacle,
  RecipeConfig,
  RosterConfig,
} from '../types';
import { PLACEMENT_PADS } from './layout';

export const SAVE_KEY = 'my_singing_nico_save_v1';
export const MAX_BAKERY_SLOTS = 3;

export interface PersistedGameState {
  version: 1;
  coins: number;
  treats: number;
  xp: number;
  level: number;
  masterMuted: boolean;
  creatures: PlacedCreature[];
  decorations: PlacedDecoration[];
  obstacles: PlacedObstacle[];
  nurseryEgg: NurseryEgg | null;
  bakeryOrders: BakeryOrder[];
  nextUid: number;
  savedAt: number;
}

export function getXpForNextLevel(level: number): number {
  return 60 + Math.max(0, level - 1) * 45;
}

export function getFeedCost(cfg: CreatureConfig, currentLevel: number): number {
  return cfg.feedCostBase + Math.floor(Math.max(0, currentLevel - 1) * 1.2);
}

export function getDecorationBonusPercent(
  decorations: PlacedDecoration[],
  roster: RosterConfig,
): number {
  const byId = new Map(roster.decorations.map((d) => [d.id, d]));
  let total = 0;
  for (const dec of decorations) {
    total += byId.get(dec.decorationId)?.bonusPercent ?? 0;
  }
  return total;
}

export function getCreatureCoinPerCycle(
  cfg: CreatureConfig,
  level: number,
  decorBonusPercent: number,
): number {
  const levelMult = 1 + Math.max(0, level - 1) * 0.25;
  const decorMult = 1 + Math.max(0, decorBonusPercent) / 100;
  return Math.max(1, Math.round(cfg.coinPerCycle * levelMult * decorMult));
}

export function getCreatureCoinCap(
  cfg: CreatureConfig,
  level: number,
  decorBonusPercent: number,
): number {
  return Math.round(getCreatureCoinPerCycle(cfg, level, decorBonusPercent) * 6);
}

function makeUid(state: PersistedGameState, prefix: string): string {
  state.nextUid += 1;
  return `${prefix}_${state.nextUid}`;
}

export function createInitialState(roster: RosterConfig, now = Date.now()): PersistedGameState {
  const starter = roster.creatures.find((c) => c.starter) ?? roster.creatures[0];
  const state: PersistedGameState = {
    version: 1,
    coins: roster.startingCoins,
    treats: roster.startingTreats,
    xp: 0,
    level: 1,
    masterMuted: false,
    creatures: [
      {
        id: starter.id,
        padIndex: starter.defaultPad,
        level: 1,
        fedCount: 0,
        muted: false,
        solo: false,
        stored: false,
        pendingCoins: 0,
        // Let Nico pop his first happy coin bubble shortly after waking (~3s)
        lastCoinAt: now - starter.coinIntervalSec * 500,
        queuedForNextBar: false,
      },
    ],
    decorations: [],
    obstacles: [],
    nurseryEgg: null,
    bakeryOrders: [],
    nextUid: 1,
    savedAt: now,
  };

  // Starter decoration (if present in roster)
  if (roster.decorations.some((d) => d.id === 'tropical_flower')) {
    state.decorations.push({
      uid: makeUid(state, 'dec'),
      decorationId: 'tropical_flower',
      padIndex: 17,
    });
  }

  // 4 scenic starter clearable obstacles along edge pads
  const starterObstacles: Array<{ id: string; padIndex: number }> = [
    { id: 'mossy_rock', padIndex: 13 },
    { id: 'flowering_bush', padIndex: 14 },
    { id: 'flowering_bush', padIndex: 15 },
    { id: 'mossy_rock', padIndex: 16 },
  ];
  for (const item of starterObstacles) {
    if (roster.obstacles.some((o) => o.id === item.id)) {
      state.obstacles.push({
        uid: makeUid(state, 'obs'),
        obstacleId: item.id,
        padIndex: item.padIndex,
      });
    }
  }

  return state;
}

export function loadSavedState(roster: RosterConfig, now = Date.now()): PersistedGameState {
  try {
    const raw = window.localStorage.getItem(SAVE_KEY);
    if (!raw) return createInitialState(roster, now);
    const parsed = JSON.parse(raw) as Partial<PersistedGameState>;
    if (!parsed || typeof parsed !== 'object') return createInitialState(roster, now);

    const creatureById = new Map(roster.creatures.map((c) => [c.id, c]));
    const decById = new Map(roster.decorations.map((d) => [d.id, d]));
    const obsById = new Map(roster.obstacles.map((o) => [o.id, o]));
    const recipeById = new Map(roster.recipes.map((r) => [r.id, r]));
    const validPadCount = PLACEMENT_PADS.length;

    const usedPads = new Set<number>();
    const seenCreatures = new Set<string>();
    const creatures: PlacedCreature[] = [];

    if (Array.isArray(parsed.creatures)) {
      for (const rawC of parsed.creatures) {
        if (!rawC || typeof rawC !== 'object') continue;
        const cfg = creatureById.get(String(rawC.id));
        if (!cfg || seenCreatures.has(cfg.id)) continue;
        seenCreatures.add(cfg.id);

        const stored = Boolean(rawC.stored);
        let padIndex =
          typeof rawC.padIndex === 'number' &&
          Number.isInteger(rawC.padIndex) &&
          rawC.padIndex >= 0 &&
          rawC.padIndex < validPadCount
            ? rawC.padIndex
            : cfg.defaultPad;

        if (!stored) {
          if (usedPads.has(padIndex)) {
            const open = PLACEMENT_PADS.find((p) => !usedPads.has(p.index));
            if (open) padIndex = open.index;
          }
          usedPads.add(padIndex);
        }

        const level = Math.max(
          1,
          Math.min(roster.maxCreatureLevel, Math.floor(Number(rawC.level) || 1)),
        );
        creatures.push({
          id: cfg.id,
          padIndex,
          level,
          fedCount: Math.max(0, Math.floor(Number(rawC.fedCount) || 0)),
          muted: Boolean(rawC.muted),
          solo: Boolean(rawC.solo),
          stored,
          pendingCoins: Math.max(0, Number(rawC.pendingCoins) || 0),
          lastCoinAt:
            typeof rawC.lastCoinAt === 'number' && Number.isFinite(rawC.lastCoinAt)
              ? Math.min(now, rawC.lastCoinAt)
              : now,
          queuedForNextBar: false,
        });
      }
    }

    // Guarantee starter creature exists
    const starter = roster.creatures.find((c) => c.starter) ?? roster.creatures[0];
    if (!seenCreatures.has(starter.id)) {
      const openPad =
        !usedPads.has(starter.defaultPad)
          ? starter.defaultPad
          : (PLACEMENT_PADS.find((p) => !usedPads.has(p.index))?.index ?? 0);
      usedPads.add(openPad);
      creatures.unshift({
        id: starter.id,
        padIndex: openPad,
        level: 1,
        fedCount: 0,
        muted: false,
        solo: false,
        stored: false,
        pendingCoins: 0,
        lastCoinAt: now,
        queuedForNextBar: false,
      });
    }

    const decorations: PlacedDecoration[] = [];
    if (Array.isArray(parsed.decorations)) {
      for (const rawD of parsed.decorations) {
        if (!rawD || typeof rawD !== 'object') continue;
        if (!decById.has(String(rawD.decorationId))) continue;
        const padIndex = Number(rawD.padIndex);
        if (!Number.isInteger(padIndex) || padIndex < 0 || padIndex >= validPadCount) continue;
        if (usedPads.has(padIndex)) continue;
        usedPads.add(padIndex);
        decorations.push({
          uid: typeof rawD.uid === 'string' && rawD.uid ? rawD.uid : `dec_r_${decorations.length}`,
          decorationId: String(rawD.decorationId),
          padIndex,
        });
      }
    }

    const obstacles: PlacedObstacle[] = [];
    if (Array.isArray(parsed.obstacles)) {
      for (const rawO of parsed.obstacles) {
        if (!rawO || typeof rawO !== 'object') continue;
        if (!obsById.has(String(rawO.obstacleId))) continue;
        const padIndex = Number(rawO.padIndex);
        if (!Number.isInteger(padIndex) || padIndex < 0 || padIndex >= validPadCount) continue;
        if (usedPads.has(padIndex)) continue;
        usedPads.add(padIndex);
        obstacles.push({
          uid: typeof rawO.uid === 'string' && rawO.uid ? rawO.uid : `obs_r_${obstacles.length}`,
          obstacleId: String(rawO.obstacleId),
          padIndex,
        });
      }
    }

    let nurseryEgg: NurseryEgg | null = null;
    if (parsed.nurseryEgg && typeof parsed.nurseryEgg === 'object') {
      const cfg = creatureById.get(String(parsed.nurseryEgg.creatureId));
      if (cfg && !seenCreatures.has(cfg.id)) {
        const startedAt = Number(parsed.nurseryEgg.startedAt) || now;
        const durationSec = Math.max(1, Number(parsed.nurseryEgg.durationSec) || cfg.hatchSeconds);
        const readyAt = Number(parsed.nurseryEgg.readyAt) || startedAt + durationSec * 1000;
        nurseryEgg = { creatureId: cfg.id, startedAt, readyAt, durationSec };
      }
    }

    const bakeryOrders: BakeryOrder[] = [];
    if (Array.isArray(parsed.bakeryOrders)) {
      for (const rawB of parsed.bakeryOrders.slice(0, MAX_BAKERY_SLOTS)) {
        if (!rawB || typeof rawB !== 'object') continue;
        const recipe = recipeById.get(String(rawB.recipeId));
        if (!recipe) continue;
        const startedAt = Number(rawB.startedAt) || now;
        const durationSec = Math.max(1, Number(rawB.durationSec) || recipe.bakeSeconds);
        const readyAt = Number(rawB.readyAt) || startedAt + durationSec * 1000;
        bakeryOrders.push({
          uid: typeof rawB.uid === 'string' && rawB.uid ? rawB.uid : `bake_r_${bakeryOrders.length}`,
          recipeId: recipe.id,
          startedAt,
          readyAt,
          durationSec,
        });
      }
    }

    const level = Math.max(1, Math.floor(Number(parsed.level) || 1));
    return {
      version: 1,
      coins: Math.max(0, Math.floor(Number(parsed.coins) ?? roster.startingCoins)),
      treats: Math.max(0, Math.floor(Number(parsed.treats) ?? roster.startingTreats)),
      xp: Math.max(0, Math.floor(Number(parsed.xp) || 0)),
      level,
      masterMuted: Boolean(parsed.masterMuted),
      creatures,
      decorations,
      obstacles,
      nurseryEgg,
      bakeryOrders,
      nextUid: Math.max(1, Math.floor(Number(parsed.nextUid) || 100)),
      savedAt: typeof parsed.savedAt === 'number' ? parsed.savedAt : now,
    };
  } catch {
    return createInitialState(roster, now);
  }
}

export function saveState(state: PersistedGameState): void {
  try {
    state.savedAt = Date.now();
    window.localStorage.setItem(SAVE_KEY, JSON.stringify(state));
  } catch {
    // Ignore storage quota or private-mode errors gracefully
  }
}

export function clearSavedState(): void {
  try {
    window.localStorage.removeItem(SAVE_KEY);
  } catch {
    // Ignore gracefully
  }
}

export function getOccupiedPadSet(state: PersistedGameState): Set<number> {
  const occupied = new Set<number>();
  for (const c of state.creatures) {
    if (!c.stored) occupied.add(c.padIndex);
  }
  for (const d of state.decorations) occupied.add(d.padIndex);
  for (const o of state.obstacles) occupied.add(o.padIndex);
  return occupied;
}

export function findOpenPad(
  state: PersistedGameState,
  preferredPadIndex?: number,
  preferStage = true,
): number | null {
  const occupied = getOccupiedPadSet(state);
  if (
    preferredPadIndex !== undefined &&
    preferredPadIndex >= 0 &&
    preferredPadIndex < PLACEMENT_PADS.length &&
    !occupied.has(preferredPadIndex)
  ) {
    return preferredPadIndex;
  }

  const ordered = preferStage
    ? [
        ...PLACEMENT_PADS.filter((p) => p.isStage),
        ...PLACEMENT_PADS.filter((p) => !p.isStage),
      ]
    : [
        ...PLACEMENT_PADS.filter((p) => !p.isStage),
        ...PLACEMENT_PADS.filter((p) => p.isStage),
      ];
  return ordered.find((p) => !occupied.has(p.index))?.index ?? null;
}

export function addXp(state: PersistedGameState, amount: number): boolean {
  if (amount <= 0) return false;
  state.xp += Math.round(amount);
  let leveledUp = false;
  while (state.xp >= getXpForNextLevel(state.level)) {
    state.xp -= getXpForNextLevel(state.level);
    state.level += 1;
    // Cheerful island level-up gift!
    state.coins += 30 + state.level * 10;
    state.treats += 2;
    leveledUp = true;
  }
  return leveledUp;
}

export function tickCoinGeneration(
  state: PersistedGameState,
  roster: RosterConfig,
  now = Date.now(),
): boolean {
  const byId = new Map(roster.creatures.map((c) => [c.id, c]));
  const bonusPct = getDecorationBonusPercent(state.decorations, roster);
  let changed = false;

  for (const creature of state.creatures) {
    if (creature.stored) {
      creature.lastCoinAt = now;
      continue;
    }
    const cfg = byId.get(creature.id);
    if (!cfg) continue;

    const intervalMs = Math.max(2000, cfg.coinIntervalSec * 1000);
    const cap = getCreatureCoinCap(cfg, creature.level, bonusPct);
    const perCycle = getCreatureCoinPerCycle(cfg, creature.level, bonusPct);

    // Muted creatures still earn softly or normally? Keep joyful & kid-friendly:
    // accrue slowly when resting, full rate when singing.
    const effectiveInterval = creature.muted ? intervalMs * 2 : intervalMs;
    const elapsed = now - creature.lastCoinAt;

    if (elapsed >= effectiveInterval) {
      const cycles = Math.floor(elapsed / effectiveInterval);
      if (creature.pendingCoins < cap) {
        const gained = Math.min(cap - creature.pendingCoins, cycles * perCycle);
        if (gained > 0) {
          creature.pendingCoins += gained;
          changed = true;
        }
      }
      creature.lastCoinAt += cycles * effectiveInterval;
      if (now - creature.lastCoinAt > effectiveInterval) {
        creature.lastCoinAt = now;
      }
    }
  }

  return changed;
}

export function getCreatureConfig(roster: RosterConfig, id: string): CreatureConfig | undefined {
  return roster.creatures.find((c) => c.id === id);
}

export function getRecipeConfig(roster: RosterConfig, id: string): RecipeConfig | undefined {
  return roster.recipes.find((r) => r.id === id);
}

export function getDecorationConfig(
  roster: RosterConfig,
  id: string,
): DecorationConfig | undefined {
  return roster.decorations.find((d) => d.id === id);
}

export function getObstacleConfig(roster: RosterConfig, id: string): ObstacleConfig | undefined {
  return roster.obstacles.find((o) => o.id === id);
}

export function allocateUid(state: PersistedGameState, prefix: string): string {
  return makeUid(state, prefix);
}

export function getSingingCount(creatures: PlacedCreature[]): number {
  const placed = creatures.filter((c) => !c.stored);
  const hasSolo = placed.some((c) => c.solo);
  return placed.filter((c) => !c.muted && (!hasSolo || c.solo)).length;
}

export interface SnapshotContext {
  audioUnlocked: boolean;
  danceParty: boolean;
  surpriseJam: boolean;
  bpm: number;
  selectedCreatureId: string | null;
  activeModal: ActiveModal;
  toast: { id: number; message: string; kind: 'info' | 'success' | 'reward' } | null;
}

export function buildSnapshot(
  state: PersistedGameState,
  ctx: SnapshotContext,
): GameStateSnapshot {
  const creatures = state.creatures.map((c) => ({ ...c }));
  const totalPendingCoins = creatures.reduce(
    (sum, c) => sum + (c.stored ? 0 : Math.floor(c.pendingCoins)),
    0,
  );
  return {
    audioUnlocked: ctx.audioUnlocked,
    coins: state.coins,
    treats: state.treats,
    xp: state.xp,
    level: state.level,
    xpForNextLevel: getXpForNextLevel(state.level),
    masterMuted: state.masterMuted,
    danceParty: ctx.danceParty,
    surpriseJam: ctx.surpriseJam,
    bpm: ctx.bpm,
    creatures,
    decorations: state.decorations.map((d) => ({ ...d })),
    obstacles: state.obstacles.map((o) => ({ ...o })),
    nurseryEgg: state.nurseryEgg ? { ...state.nurseryEgg } : null,
    bakeryOrders: state.bakeryOrders.map((b) => ({ ...b })),
    selectedCreatureId: ctx.selectedCreatureId,
    activeModal: ctx.activeModal,
    unlockedIds: creatures.map((c) => c.id),
    totalPendingCoins,
    singingCount: getSingingCount(creatures),
    toast: ctx.toast ? { ...ctx.toast } : null,
  };
}
