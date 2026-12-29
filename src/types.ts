export type MusicalElement = 'vocal' | 'groove' | 'harmony' | 'percussion';

export interface CreatureConfig {
  id: string;
  name: string;
  monsterName: string;
  relation: string;
  relationPt: string;
  element: MusicalElement;
  instrument: string;
  stemDescription: string;
  unlockCost: number;
  hatchSeconds: number;
  coinPerCycle: number;
  coinIntervalSec: number;
  feedCostBase: number;
  unlockOrder: number;
  starter: boolean;
  accentColor: string;
  visualTraits: string;
  bio: string;
  sprites: {
    idle: string;
    sing: string;
  };
  eggSprite: string;
  audioStem: string;
  defaultPad: number;
}

export interface RecipeConfig {
  id: string;
  name: string;
  subtitle: string;
  cost: number;
  treats: number;
  bakeSeconds: number;
  xp: number;
  icon: string;
}

export interface DecorationConfig {
  id: string;
  name: string;
  cost: number;
  xp: number;
  bonusPercent: number;
  sprite: string;
  description: string;
}

export interface ObstacleConfig {
  id: string;
  name: string;
  clearCost: number;
  xp: number;
  sprite: string;
}

export interface RosterConfig {
  title: string;
  bpm: number;
  dancePartyBpm: number;
  timeSignature: [number, number];
  loopBars: number;
  key: string;
  startingCoins: number;
  startingTreats: number;
  maxCreatureLevel: number;
  creatures: CreatureConfig[];
  recipes: RecipeConfig[];
  decorations: DecorationConfig[];
  obstacles: ObstacleConfig[];
}

export interface PlacedCreature {
  id: string;
  padIndex: number;
  level: number;
  fedCount: number;
  muted: boolean;
  solo: boolean;
  stored: boolean;
  pendingCoins: number;
  lastCoinAt: number;
  queuedForNextBar?: boolean;
}

export interface PlacedDecoration {
  uid: string;
  decorationId: string;
  padIndex: number;
}

export interface PlacedObstacle {
  uid: string;
  obstacleId: string;
  padIndex: number;
}

export interface NurseryEgg {
  creatureId: string;
  startedAt: number;
  readyAt: number;
  durationSec: number;
}

export interface BakeryOrder {
  uid: string;
  recipeId: string;
  startedAt: number;
  readyAt: number;
  durationSec: number;
}

export interface GameStateSnapshot {
  audioUnlocked: boolean;
  coins: number;
  treats: number;
  xp: number;
  level: number;
  xpForNextLevel: number;
  masterMuted: boolean;
  danceParty: boolean;
  surpriseJam: boolean;
  bpm: number;
  creatures: PlacedCreature[];
  decorations: PlacedDecoration[];
  obstacles: PlacedObstacle[];
  nurseryEgg: NurseryEgg | null;
  bakeryOrders: BakeryOrder[];
  selectedCreatureId: string | null;
  activeModal: ActiveModal;
  unlockedIds: string[];
  totalPendingCoins: number;
  singingCount: number;
  toast: { id: number; message: string; kind: 'info' | 'success' | 'reward' } | null;
}

export type ActiveModal =
  | null
  | 'nursery'
  | 'bakery'
  | 'mixer'
  | 'shop'
  | 'creature'
  | 'hatch-reveal';

export interface VoiceStatus {
  id: string;
  active: boolean;
  queued: boolean;
  muted: boolean;
  solo: boolean;
  level: number;
  energy: number;
}

export interface BeatEvent {
  bar: number;
  beat: number;
  sixteenth: number;
  stepIndex?: number;
  time: number;
  bpm: number;
}

export type DanceStyle = 'lead' | 'bass' | 'pup' | 'percussion' | 'harmony' | 'brass';

export interface StemEnvelopeEntry {
  danceStyle: DanceStyle;
  quietBars: number;
  steps: number[];
  onsets: number[];
}

export interface StemEnvelopesConfig {
  bpm: number;
  loopBars: number;
  stepsPerBar: number;
  totalSteps: number;
  creatures: Record<string, StemEnvelopeEntry>;
}

export interface SongPosition {
  bar: number;
  beat: number;
  sixteenth: number;
  stepIndex: number;
  stepFloat: number;
  beatFloat: number;
  running: boolean;
}

export type SfxName = 'coin' | 'bake' | 'feed' | 'hatch' | 'place' | 'clear' | 'party' | 'tap' | 'levelup';

export interface ISoundEngine {
  init(): Promise<void>;
  unlock(): Promise<void>;
  isUnlocked(): boolean;
  getTransportState(): 'stopped' | 'started' | 'paused';
  getBpm(): number;
  setBpm(bpm: number): void;
  setDanceParty(enabled: boolean): void;
  triggerSurpriseJam(): void;
  setMasterMuted(muted: boolean): void;
  isMasterMuted(): boolean;
  syncPlacedCreatures(creatures: PlacedCreature[], quantizeNew?: boolean): void;
  setCreatureMuted(id: string, muted: boolean): void;
  setCreatureSolo(id: string, solo: boolean): void;
  setCreatureLevel(id: string, level: number): void;
  unmuteAll(): void;
  getActiveVoices(): string[];
  getVoiceStatuses(): VoiceStatus[];
  getVoiceEnergy(id: string): number;
  getSongPosition(): SongPosition;
  getActiveSourceCount(): number;
  getPeakDb(): number;
  getLoadedStemIds(): string[];
  playSfx(name: SfxName): void;
  onBeat(cb: (ev: BeatEvent) => void): () => void;
  onQueueCommitted(cb: (creatureId: string) => void): () => void;
  dispose(): void;
}

export interface IGameController {
  readonly roster: RosterConfig;
  getSnapshot(): GameStateSnapshot;
  subscribe(listener: (snap: GameStateSnapshot) => void): () => void;
  wakeIsland(): Promise<void>;
  openModal(modal: ActiveModal, creatureId?: string | null): void;
  closeModal(): void;
  selectCreature(id: string | null): void;
  collectAllCoins(): number;
  collectCreatureCoins(id: string): number;
  startHatch(creatureId: string): boolean;
  completeHatch(): string | null;
  placeStoredCreature(creatureId: string): boolean;
  startBake(recipeId: string): boolean;
  collectBake(uid: string): boolean;
  feedCreature(id: string): boolean;
  buyDecoration(decorationId: string): boolean;
  clearObstacle(uid: string): boolean;
  toggleMuteCreature(id: string): void;
  toggleSoloCreature(id: string): void;
  unmuteAll(): void;
  toggleMasterMute(): void;
  toggleDanceParty(): void;
  triggerSurpriseJam(): void;
  resetProgress(): void;
  dismissToast(): void;
  getLastHatchedId(): string | null;
  getFps(): number;
  getDebugTelemetry(): DebugTelemetry;
  destroy(): void;
}

export interface DebugTelemetry {
  bpm: number;
  transportState: string;
  activeVoices: string[];
  queuedVoices: string[];
  loadedStems: string[];
  activeSourceCount: number;
  peakDb: number;
  coins: number;
  treats: number;
  xp: number;
  level: number;
  fps: number;
  unlockedCount: number;
  placedCount: number;
  danceParty: boolean;
  masterMuted: boolean;
  audioUnlocked: boolean;
  triggerCollect: () => number;
  muteCreature: (id: string, muted?: boolean) => void;
  soloCreature: (id: string, solo?: boolean) => void;
  unlockCreature: (id: string) => boolean;
  grantResources: (coins: number, treats: number) => void;
  fastForwardTimers: () => void;
  openModal: (modal: ActiveModal, creatureId?: string | null) => void;
  exportState: () => GameStateSnapshot;
}

declare global {
  interface Window {
    __DEBUG__?: DebugTelemetry;
  }
}
