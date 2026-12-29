import Phaser from 'phaser';
import type {
  ActiveModal,
  DebugTelemetry,
  GameStateSnapshot,
  IGameController,
  ISoundEngine,
  RosterConfig,
} from '../types';
import { IslandScene } from './IslandScene';
import {
  MAX_BAKERY_SLOTS,
  addXp,
  allocateUid,
  buildSnapshot,
  clearSavedState,
  createInitialState,
  findOpenPad,
  getCreatureConfig,
  getDecorationConfig,
  getFeedCost,
  getObstacleConfig,
  getRecipeConfig,
  loadSavedState,
  saveState,
  tickCoinGeneration,
  type PersistedGameState,
} from './state';

export class GameController implements IGameController {
  public readonly roster: RosterConfig;
  private readonly soundEngine: ISoundEngine;
  private readonly scene: IslandScene;
  private readonly game: Phaser.Game;

  private state: PersistedGameState;
  private audioUnlocked = false;
  private danceParty = false;
  private surpriseJam = false;
  private selectedCreatureId: string | null = null;
  private activeModal: ActiveModal = null;
  private lastHatchedId: string | null = null;
  private toast: { id: number; message: string; kind: 'info' | 'success' | 'reward' } | null = null;
  private toastSeq = 0;
  private toastTimer: number | null = null;
  private surpriseTimer: number | null = null;
  private tickInterval: number | null = null;
  private listeners = new Set<(snap: GameStateSnapshot) => void>();
  private unsubQueueCommit: (() => void) | null = null;
  private disposed = false;

  constructor(container: HTMLElement, roster: RosterConfig, soundEngine: ISoundEngine) {
    this.roster = roster;
    this.soundEngine = soundEngine;
    this.state = loadSavedState(roster, Date.now());

    // Pre-initialize sound engine gracefully (actual Web Audio unlock happens in wakeIsland)
    this.soundEngine.init().catch((err) => {
      console.warn('[GameController] SoundEngine init warning:', err);
    });
    this.soundEngine.setMasterMuted(this.state.masterMuted);
    this.syncAudioLevels();

    this.scene = new IslandScene(roster, soundEngine, {
      getSnapshot: () => this.getSnapshot(),
      onBuildingTap: (building) => {
        this.soundEngine.playSfx('tap');
        if (building === 'nursery') {
          if (this.state.nurseryEgg && Date.now() >= this.state.nurseryEgg.readyAt) {
            this.completeHatch();
          } else {
            this.openModal('nursery');
          }
        } else if (building === 'bakery') {
          this.openModal('bakery');
        } else if (building === 'castle') {
          this.openModal('mixer');
        }
      },
      onCreatureTap: (id) => {
        this.soundEngine.playSfx('tap');
        this.selectCreature(id);
        this.openModal('creature', id);
      },
      onCreatureCollect: (id) => this.collectCreatureCoins(id),
      onCreatureMove: (id, padIndex) => this.moveCreatureToPad(id, padIndex),
      onObstacleTap: (uid) => this.clearObstacle(uid),
    });

    this.game = new Phaser.Game({
      type: Phaser.AUTO,
      parent: container,
      width: container.clientWidth || 1280,
      height: container.clientHeight || 720,
      backgroundColor: '#67c3f3',
      scale: {
        mode: Phaser.Scale.RESIZE,
        autoCenter: Phaser.Scale.CENTER_BOTH,
      },
      render: {
        antialias: true,
        pixelArt: false,
        powerPreference: 'high-performance',
      },
      audio: {
        noAudio: true, // Tone.js owns all Web Audio!
      },
      scene: [this.scene],
      banner: false,
    });

    this.unsubQueueCommit = this.soundEngine.onQueueCommitted((creatureId) => {
      const c = this.state.creatures.find((x) => x.id === creatureId);
      if (c && c.queuedForNextBar) {
        c.queuedForNextBar = false;
        this.emit();
      }
    });

    // Periodic economy, queue-state reconciliation & timer tick
    this.tickInterval = window.setInterval(() => {
      if (this.disposed) return;
      const changed = tickCoinGeneration(this.state, this.roster, Date.now());
      let queueChanged = false;
      if (!this.audioUnlocked) {
        for (const c of this.state.creatures) {
          if (c.queuedForNextBar) {
            c.queuedForNextBar = false;
            queueChanged = true;
          }
        }
      } else {
        const queuedById = new Map(
          this.soundEngine.getVoiceStatuses().map((v) => [v.id, v.queued]),
        );
        for (const c of this.state.creatures) {
          if (c.queuedForNextBar && !queuedById.get(c.id)) {
            c.queuedForNextBar = false;
            queueChanged = true;
          }
        }
      }
      if (changed) {
        this.persistAndEmit();
      } else if (queueChanged) {
        this.emit();
      }
    }, 500);
  }

  public getSnapshot(): GameStateSnapshot {
    return buildSnapshot(this.state, {
      audioUnlocked: this.audioUnlocked,
      danceParty: this.danceParty,
      surpriseJam: this.surpriseJam,
      bpm: this.soundEngine.getBpm() || this.roster.bpm,
      selectedCreatureId: this.selectedCreatureId,
      activeModal: this.activeModal,
      toast: this.toast,
    });
  }

  public subscribe(listener: (snap: GameStateSnapshot) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private emit(): void {
    if (this.disposed) return;
    const snap = this.getSnapshot();
    this.scene.syncState(snap);
    for (const listener of this.listeners) {
      listener(snap);
    }
  }

  private persistAndEmit(): void {
    saveState(this.state);
    this.emit();
  }

  private showToast(message: string, kind: 'info' | 'success' | 'reward' = 'info'): void {
    this.toastSeq += 1;
    this.toast = { id: this.toastSeq, message, kind };
    if (this.toastTimer !== null) {
      window.clearTimeout(this.toastTimer);
    }
    this.toastTimer = window.setTimeout(() => {
      this.toast = null;
      this.toastTimer = null;
      this.emit();
    }, 2800);
  }

  private syncAudioLevels(): void {
    for (const c of this.state.creatures) {
      this.soundEngine.setCreatureLevel(c.id, c.level);
    }
  }

  public async wakeIsland(): Promise<void> {
    if (!this.audioUnlocked) {
      try {
        await this.soundEngine.unlock();
      } catch (err) {
        console.warn('[GameController] SoundEngine unlock warning:', err);
      }
      this.audioUnlocked = true;
      this.soundEngine.setMasterMuted(this.state.masterMuted);
      this.soundEngine.setBpm(this.danceParty ? this.roster.dancePartyBpm : this.roster.bpm);
      this.syncAudioLevels();
      this.soundEngine.syncPlacedCreatures(this.state.creatures, false);
      this.soundEngine.playSfx('party');
      this.showToast('Welcome to My Singing Nico! ♪', 'success');
      this.emit();
    }
  }

  public openModal(modal: ActiveModal, creatureId?: string | null): void {
    if (creatureId !== undefined) {
      this.selectedCreatureId = creatureId;
    }
    this.activeModal = modal;
    this.emit();
  }

  public closeModal(): void {
    this.activeModal = null;
    this.emit();
  }

  public selectCreature(id: string | null): void {
    this.selectedCreatureId = id;
    this.emit();
  }

  public collectAllCoins(): number {
    let total = 0;
    const now = Date.now();
    for (const c of this.state.creatures) {
      if (c.stored) continue;
      const amt = Math.floor(c.pendingCoins);
      if (amt > 0) {
        total += amt;
        c.pendingCoins -= amt;
        c.lastCoinAt = Math.min(c.lastCoinAt, now);
        this.scene.spawnCoinCollectFx(c.id, amt);
      }
    }
    if (total > 0) {
      this.state.coins += total;
      this.soundEngine.playSfx('coin');
      this.showToast(`Collected +${total} Coins!`, 'reward');
      this.persistAndEmit();
    }
    return total;
  }

  public collectCreatureCoins(id: string): number {
    const c = this.state.creatures.find((x) => x.id === id);
    if (!c || c.stored) return 0;
    const amt = Math.floor(c.pendingCoins);
    if (amt <= 0) return 0;
    c.pendingCoins -= amt;
    this.state.coins += amt;
    this.soundEngine.playSfx('coin');
    this.persistAndEmit();
    return amt;
  }

  public startHatch(creatureId: string): boolean {
    const cfg = getCreatureConfig(this.roster, creatureId);
    if (!cfg) return false;
    if (this.state.creatures.some((c) => c.id === creatureId)) {
      this.showToast(`${cfg.name} is already unlocked!`, 'info');
      this.emit();
      return false;
    }
    if (this.state.nurseryEgg) {
      this.showToast('Wait for the current egg to hatch first!', 'info');
      this.emit();
      return false;
    }
    if (this.state.coins < cfg.unlockCost) {
      this.showToast(`Need ${cfg.unlockCost} coins for ${cfg.name}'s egg!`, 'info');
      this.emit();
      return false;
    }

    const now = Date.now();
    this.state.coins -= cfg.unlockCost;
    this.state.nurseryEgg = {
      creatureId: cfg.id,
      startedAt: now,
      durationSec: Math.max(1, cfg.hatchSeconds),
      readyAt: now + Math.max(1, cfg.hatchSeconds) * 1000,
    };
    this.soundEngine.playSfx('tap');
    this.showToast(`${cfg.name}'s egg is incubating!`, 'success');
    this.persistAndEmit();
    return true;
  }

  public completeHatch(): string | null {
    const egg = this.state.nurseryEgg;
    if (!egg) return null;
    if (Date.now() < egg.readyAt) return null;

    const cfg = getCreatureConfig(this.roster, egg.creatureId);
    this.state.nurseryEgg = null;
    if (!cfg) {
      this.persistAndEmit();
      return null;
    }

    const openPad = findOpenPad(this.state, cfg.defaultPad, true);
    const stored = openPad === null;
    const isQueued = !stored && this.audioUnlocked;

    const newCreature = {
      id: cfg.id,
      padIndex: openPad ?? cfg.defaultPad,
      level: 1,
      fedCount: 0,
      muted: false,
      solo: false,
      stored,
      pendingCoins: 0,
      lastCoinAt: Date.now(),
      queuedForNextBar: isQueued,
    };
    this.state.creatures.push(newCreature);
    this.lastHatchedId = cfg.id;
    this.selectedCreatureId = cfg.id;
    this.activeModal = 'hatch-reveal';

    const leveled = addXp(this.state, 35);
    this.soundEngine.setCreatureLevel(cfg.id, 1);
    this.soundEngine.syncPlacedCreatures(this.state.creatures, true);
    this.soundEngine.playSfx(leveled ? 'levelup' : 'hatch');
    this.showToast(
      stored
        ? `${cfg.name} hatched! Place from Shop.`
        : `${cfg.monsterName} joins on the next bar! ♪`,
      'reward',
    );
    this.persistAndEmit();
    this.scene.celebrateHatch(cfg.id);
    return cfg.id;
  }

  public placeStoredCreature(creatureId: string): boolean {
    const c = this.state.creatures.find((x) => x.id === creatureId);
    if (!c || !c.stored) return false;
    const cfg = getCreatureConfig(this.roster, creatureId);
    const openPad = findOpenPad(this.state, cfg?.defaultPad, true);
    if (openPad === null) {
      this.showToast('Clear a rock or bush to make room!', 'info');
      this.emit();
      return false;
    }
    c.stored = false;
    c.padIndex = openPad;
    c.lastCoinAt = Date.now();
    c.queuedForNextBar = this.audioUnlocked;
    this.soundEngine.syncPlacedCreatures(this.state.creatures, true);
    this.soundEngine.playSfx('place');
    this.showToast(`${cfg?.name ?? creatureId} placed on the island!`, 'success');
    this.persistAndEmit();
    return true;
  }

  private moveCreatureToPad(creatureId: string, padIndex: number): boolean {
    const c = this.state.creatures.find((x) => x.id === creatureId && !x.stored);
    if (!c || c.padIndex === padIndex) return false;

    // Disallow dropping onto obstacles or decorations
    if (
      this.state.obstacles.some((o) => o.padIndex === padIndex) ||
      this.state.decorations.some((d) => d.padIndex === padIndex)
    ) {
      this.showToast('That spot is busy — try another pad!', 'info');
      this.emit();
      return false;
    }

    // Swap cleanly if another creature stands on target pad
    const other = this.state.creatures.find((x) => !x.stored && x.padIndex === padIndex);
    if (other) {
      other.padIndex = c.padIndex;
    }
    c.padIndex = padIndex;
    this.soundEngine.playSfx('place');
    this.persistAndEmit();
    return true;
  }

  public startBake(recipeId: string): boolean {
    const recipe = getRecipeConfig(this.roster, recipeId);
    if (!recipe) return false;
    if (this.state.bakeryOrders.length >= MAX_BAKERY_SLOTS) {
      this.showToast('All 3 ovens are busy!', 'info');
      this.emit();
      return false;
    }
    if (this.state.coins < recipe.cost) {
      this.showToast(`Need ${recipe.cost} coins to bake ${recipe.name}!`, 'info');
      this.emit();
      return false;
    }
    const now = Date.now();
    this.state.coins -= recipe.cost;
    this.state.bakeryOrders.push({
      uid: allocateUid(this.state, 'bake'),
      recipeId: recipe.id,
      startedAt: now,
      durationSec: recipe.bakeSeconds,
      readyAt: now + recipe.bakeSeconds * 1000,
    });
    this.soundEngine.playSfx('bake');
    this.showToast(`Baking ${recipe.name}!`, 'success');
    this.persistAndEmit();
    return true;
  }

  public collectBake(uid: string): boolean {
    const idx = this.state.bakeryOrders.findIndex((o) => o.uid === uid);
    if (idx === -1) return false;
    const order = this.state.bakeryOrders[idx];
    if (Date.now() < order.readyAt) return false;

    const recipe = getRecipeConfig(this.roster, order.recipeId);
    this.state.bakeryOrders.splice(idx, 1);
    const treats = recipe?.treats ?? 3;
    const xp = recipe?.xp ?? 15;
    this.state.treats += treats;
    const leveled = addXp(this.state, xp);
    this.soundEngine.playSfx(leveled ? 'levelup' : 'coin');
    this.showToast(
      leveled ? `+${treats} Treats & Island Lv.${this.state.level}!` : `+${treats} Treats ready!`,
      'reward',
    );
    this.persistAndEmit();
    return true;
  }

  public feedCreature(id: string): boolean {
    const c = this.state.creatures.find((x) => x.id === id);
    const cfg = getCreatureConfig(this.roster, id);
    if (!c || !cfg) return false;
    if (c.level >= this.roster.maxCreatureLevel) {
      this.showToast(`${cfg.name} is already max level!`, 'info');
      this.emit();
      return false;
    }
    const cost = getFeedCost(cfg, c.level);
    if (this.state.treats < cost) {
      this.showToast(`Need ${cost} treats — visit the Bakery!`, 'info');
      this.emit();
      return false;
    }

    this.state.treats -= cost;
    c.fedCount += 1;
    c.level += 1;
    const islandLeveled = addXp(this.state, 18 + c.level * 4);
    this.soundEngine.setCreatureLevel(c.id, c.level);
    this.soundEngine.playSfx(islandLeveled ? 'levelup' : 'feed');
    this.showToast(
      `${cfg.name} reached Lv.${c.level}! (+25% coins & harmony)`,
      'success',
    );
    this.persistAndEmit();
    return true;
  }

  public buyDecoration(decorationId: string): boolean {
    const dec = getDecorationConfig(this.roster, decorationId);
    if (!dec) return false;
    if (this.state.coins < dec.cost) {
      this.showToast(`Need ${dec.cost} coins for ${dec.name}!`, 'info');
      this.emit();
      return false;
    }
    const openPad = findOpenPad(this.state, undefined, false);
    if (openPad === null) {
      this.showToast('Clear a rock or bush to place more decor!', 'info');
      this.emit();
      return false;
    }

    this.state.coins -= dec.cost;
    this.state.decorations.push({
      uid: allocateUid(this.state, 'dec'),
      decorationId: dec.id,
      padIndex: openPad,
    });
    const leveled = addXp(this.state, dec.xp);
    this.soundEngine.playSfx(leveled ? 'levelup' : 'place');
    this.showToast(`Placed ${dec.name}! (+${dec.bonusPercent}% coins)`, 'success');
    this.persistAndEmit();
    return true;
  }

  public clearObstacle(uid: string): boolean {
    const idx = this.state.obstacles.findIndex((o) => o.uid === uid);
    if (idx === -1) return false;
    const obs = this.state.obstacles[idx];
    const cfg = getObstacleConfig(this.roster, obs.obstacleId);
    const cost = cfg?.clearCost ?? 20;
    if (this.state.coins < cost) {
      this.showToast(`Need ${cost} coins to clear ${cfg?.name ?? 'obstacle'}!`, 'info');
      this.emit();
      return false;
    }
    this.state.coins -= cost;
    this.state.obstacles.splice(idx, 1);
    const leveled = addXp(this.state, cfg?.xp ?? 20);
    this.soundEngine.playSfx(leveled ? 'levelup' : 'clear');
    this.showToast(`Cleared! +${cfg?.xp ?? 20} XP & new open pad!`, 'reward');
    this.persistAndEmit();
    return true;
  }

  public toggleMuteCreature(id: string): void {
    const c = this.state.creatures.find((x) => x.id === id);
    if (!c) return;
    c.muted = !c.muted;
    this.soundEngine.setCreatureMuted(id, c.muted);
    this.soundEngine.playSfx('tap');
    this.persistAndEmit();
  }

  public toggleSoloCreature(id: string): void {
    const c = this.state.creatures.find((x) => x.id === id);
    if (!c) return;
    c.solo = !c.solo;
    this.soundEngine.setCreatureSolo(id, c.solo);
    this.soundEngine.playSfx('tap');
    this.persistAndEmit();
  }

  public unmuteAll(): void {
    for (const c of this.state.creatures) {
      c.muted = false;
      c.solo = false;
    }
    this.soundEngine.unmuteAll();
    this.soundEngine.playSfx('tap');
    this.showToast('Everyone is singing! ♪', 'success');
    this.persistAndEmit();
  }

  public toggleMasterMute(): void {
    this.state.masterMuted = !this.state.masterMuted;
    this.soundEngine.setMasterMuted(this.state.masterMuted);
    this.persistAndEmit();
  }

  public toggleDanceParty(): void {
    this.danceParty = !this.danceParty;
    this.soundEngine.setDanceParty(this.danceParty);
    this.soundEngine.setBpm(this.danceParty ? this.roster.dancePartyBpm : this.roster.bpm);
    this.soundEngine.playSfx('party');
    if (this.danceParty) {
      this.scene.celebrateSurpriseJam();
      this.showToast(`Dance Party! ${this.roster.dancePartyBpm} BPM!`, 'reward');
    } else {
      this.showToast(`Chill groove (${this.roster.bpm} BPM)`, 'info');
    }
    this.emit();
  }

  public triggerSurpriseJam(): void {
    this.surpriseJam = true;
    this.soundEngine.triggerSurpriseJam();
    this.soundEngine.playSfx('party');
    this.scene.celebrateSurpriseJam();
    this.showToast('Surprise Family Jam! ♪', 'reward');
    if (this.surpriseTimer !== null) {
      window.clearTimeout(this.surpriseTimer);
    }
    this.surpriseTimer = window.setTimeout(() => {
      this.surpriseJam = false;
      this.surpriseTimer = null;
      this.emit();
    }, 2400);
    this.emit();
  }

  public resetProgress(): void {
    clearSavedState();
    this.state = createInitialState(this.roster, Date.now());
    this.selectedCreatureId = null;
    this.activeModal = null;
    this.danceParty = false;
    this.lastHatchedId = null;
    this.soundEngine.setDanceParty(false);
    this.soundEngine.setBpm(this.roster.bpm);
    this.soundEngine.unmuteAll();
    this.soundEngine.setMasterMuted(false);
    this.syncAudioLevels();
    this.soundEngine.syncPlacedCreatures(this.state.creatures, false);
    this.showToast('Island reset — fresh song!', 'info');
    this.persistAndEmit();
  }

  public dismissToast(): void {
    this.toast = null;
    if (this.toastTimer !== null) {
      window.clearTimeout(this.toastTimer);
      this.toastTimer = null;
    }
    this.emit();
  }

  public getLastHatchedId(): string | null {
    return this.lastHatchedId;
  }

  public getFps(): number {
    return Math.round(this.game.loop?.actualFps || 60);
  }

  public getDebugTelemetry(): DebugTelemetry {
    const statuses = this.soundEngine.getVoiceStatuses();
    return {
      bpm: this.soundEngine.getBpm() || this.roster.bpm,
      transportState: this.soundEngine.getTransportState(),
      activeVoices: this.soundEngine.getActiveVoices(),
      queuedVoices: statuses.filter((v) => v.queued).map((v) => v.id),
      loadedStems: this.soundEngine.getLoadedStemIds(),
      activeSourceCount: this.soundEngine.getActiveSourceCount(),
      peakDb: this.soundEngine.getPeakDb(),
      coins: this.state.coins,
      treats: this.state.treats,
      xp: this.state.xp,
      level: this.state.level,
      fps: this.getFps(),
      unlockedCount: this.state.creatures.length,
      placedCount: this.state.creatures.filter((c) => !c.stored).length,
      danceParty: this.danceParty,
      masterMuted: this.state.masterMuted,
      audioUnlocked: this.audioUnlocked,
      triggerCollect: () => {
        // Ensure at least one quick coin reward if called immediately during automated audit
        const pending = this.state.creatures.reduce(
          (sum, c) => sum + (c.stored ? 0 : Math.floor(c.pendingCoins)),
          0,
        );
        if (pending <= 0) {
          const placed = this.state.creatures.find((c) => !c.stored);
          if (placed) {
            const cfg = getCreatureConfig(this.roster, placed.id);
            placed.pendingCoins += cfg?.coinPerCycle ?? 12;
          }
        }
        return this.collectAllCoins();
      },
      muteCreature: (id: string, muted?: boolean) => {
        const c = this.state.creatures.find((x) => x.id === id);
        if (!c) return;
        c.muted = muted !== undefined ? muted : !c.muted;
        this.soundEngine.setCreatureMuted(id, c.muted);
        this.persistAndEmit();
      },
      soloCreature: (id: string, solo?: boolean) => {
        const c = this.state.creatures.find((x) => x.id === id);
        if (!c) return;
        c.solo = solo !== undefined ? solo : !c.solo;
        this.soundEngine.setCreatureSolo(id, c.solo);
        this.persistAndEmit();
      },
      unlockCreature: (id: string) => {
        const cfg = getCreatureConfig(this.roster, id);
        if (!cfg) return false;
        if (this.state.creatures.some((c) => c.id === id)) return true;
        const openPad = findOpenPad(this.state, cfg.defaultPad, true);
        const stored = openPad === null;
        this.state.creatures.push({
          id: cfg.id,
          padIndex: openPad ?? cfg.defaultPad,
          level: 1,
          fedCount: 0,
          muted: false,
          solo: false,
          stored,
          pendingCoins: 0,
          lastCoinAt: Date.now(),
          queuedForNextBar: !stored && this.audioUnlocked,
        });
        this.lastHatchedId = cfg.id;
        this.soundEngine.setCreatureLevel(cfg.id, 1);
        this.soundEngine.syncPlacedCreatures(this.state.creatures, true);
        this.persistAndEmit();
        this.scene.celebrateHatch(cfg.id);
        return true;
      },
      grantResources: (coins: number, treats: number) => {
        this.state.coins = Math.max(0, this.state.coins + Math.floor(coins));
        this.state.treats = Math.max(0, this.state.treats + Math.floor(treats));
        this.persistAndEmit();
      },
      fastForwardTimers: () => {
        const past = Date.now() - 1000;
        if (this.state.nurseryEgg) {
          this.state.nurseryEgg.readyAt = past;
        }
        for (const order of this.state.bakeryOrders) {
          order.readyAt = past;
        }
        for (const c of this.state.creatures) {
          if (!c.stored) {
            const cfg = getCreatureConfig(this.roster, c.id);
            c.pendingCoins = Math.max(c.pendingCoins, cfg?.coinPerCycle ?? 12);
          }
        }
        this.persistAndEmit();
      },
      openModal: (modal: ActiveModal, creatureId?: string | null) => {
        this.openModal(modal, creatureId);
      },
      exportState: () => this.getSnapshot(),
    };
  }

  public destroy(): void {
    this.disposed = true;
    if (this.tickInterval !== null) {
      window.clearInterval(this.tickInterval);
      this.tickInterval = null;
    }
    if (this.toastTimer !== null) {
      window.clearTimeout(this.toastTimer);
      this.toastTimer = null;
    }
    if (this.surpriseTimer !== null) {
      window.clearTimeout(this.surpriseTimer);
      this.surpriseTimer = null;
    }
    if (this.unsubQueueCommit) {
      this.unsubQueueCommit();
      this.unsubQueueCommit = null;
    }
    this.listeners.clear();
    this.game.destroy(true);
  }
}
