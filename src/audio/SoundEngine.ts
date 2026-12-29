import * as Tone from 'tone';
import stemEnvelopesData from '../config/stemEnvelopes.json';
import type {
  BeatEvent,
  ISoundEngine,
  PlacedCreature,
  RosterConfig,
  SfxName,
  SongPosition,
  StemEnvelopesConfig,
  VoiceStatus,
} from '../types';

const AUDIO_CACHE_BUST = 'v=3';
const stemEnvelopes = stemEnvelopesData as StemEnvelopesConfig;

/**
 * Optional Custom Family Audio Hook:
 * Drop custom family recordings (e.g. `./family_audio/nicolas.m4a` or copied to
 * `public/assets/audio/custom/<id>.m4a`) and swap `resolveStemUrl(defaultUrl)`
 * below to layer or replace any synthesized stem seamlessly on the same master clock!
 */
function resolveAudioUrl(defaultPath: string): string {
  const cleaned = defaultPath.replace(/^\.?\//, '');
  const sep = cleaned.includes('?') ? '&' : '?';
  return `./${cleaned}${sep}${AUDIO_CACHE_BUST}`;
}

const SFX_NAMES: SfxName[] = [
  'coin',
  'bake',
  'feed',
  'hatch',
  'place',
  'clear',
  'party',
  'tap',
  'levelup',
];

interface CreatureChannel {
  id: string;
  url: string;
  buffer: AudioBuffer | null;
  gainNode: GainNode | null;
  activeSource: AudioBufferSourceNode | null;
  stopTimerId: number | null;
  loaded: boolean;
  placed: boolean;
  queued: boolean;
  muted: boolean;
  solo: boolean;
  level: number;
  energy: number;
  scheduledQueueEventId: number | null;
  fallbackQueueTimerId: number | null;
}

export class SoundEngine implements ISoundEngine {
  private readonly roster: RosterConfig;
  private readonly baseBpm: number;
  private readonly dancePartyBpm: number;
  private readonly beatsPerBar: number;
  private readonly loopBars: number;
  private readonly stepsPerBar = 16;
  private readonly totalSteps: number;
  private readonly baseLoopDurationSec: number;

  // Pure linear non-clipping native Web Audio bus (zero Compressor/Limiter zipper distortion!)
  private rawCtx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private warmFilter: BiquadFilterNode | null = null;
  private masterAnalyser: AnalyserNode | null = null;
  private analyserBuf: Float32Array<ArrayBuffer> | null = null;
  private sfxGain: GainNode | null = null;

  private channels = new Map<string, CreatureChannel>();
  private sfxBuffers = new Map<SfxName, AudioBuffer>();

  private beatListeners = new Set<(ev: BeatEvent) => void>();
  private queueListeners = new Set<(creatureId: string) => void>();

  private initialized = false;
  private initPromise: Promise<void> | null = null;
  private unlocked = false;
  private transportStarted = false;
  private unlockReconcileTimer: number | null = null;
  private masterMuted = false;
  private currentBpm: number;
  private danceParty = false;
  private surpriseTimer: number | null = null;
  private beatEventId: number | null = null;
  private latestPeakDb = -90;
  private pendingPlacedCreatures: PlacedCreature[] = [];
  private disposed = false;

  // Anchor clock mapping AudioContext.currentTime <-> musical loop fraction seamlessly
  private songOriginCtxTime = 0;
  private songPhaseOffsetFrac = 0;

  constructor(roster: RosterConfig) {
    this.roster = roster;
    this.baseBpm = roster.bpm || 108;
    this.dancePartyBpm = roster.dancePartyBpm || 118;
    this.beatsPerBar = roster.timeSignature?.[0] || 4;
    this.loopBars = roster.loopBars || 16;
    this.totalSteps = this.loopBars * this.stepsPerBar;
    this.currentBpm = this.baseBpm;
    this.baseLoopDurationSec =
      (this.loopBars * this.beatsPerBar * 60) / this.baseBpm;
  }

  private getCurrentLoopDurationSec(): number {
    return (this.loopBars * this.beatsPerBar * 60) / Math.max(1, this.currentBpm);
  }

  private getCurrentLoopFraction(): number {
    if (!this.rawCtx || !this.unlocked || this.getTransportState() !== 'started') {
      return this.songPhaseOffsetFrac;
    }
    const dur = this.getCurrentLoopDurationSec();
    if (dur <= 0) return 0;
    const elapsed = Math.max(0, this.rawCtx.currentTime - this.songOriginCtxTime);
    const frac = this.songPhaseOffsetFrac + elapsed / dur;
    return ((frac % 1) + 1) % 1;
  }

  private reanchorPhaseAtNow(): void {
    const frac = this.getCurrentLoopFraction();
    this.songPhaseOffsetFrac = frac;
    this.songOriginCtxTime = this.rawCtx ? this.rawCtx.currentTime : 0;
  }

  async init(): Promise<void> {
    if (this.initialized) return;
    if (this.initPromise) return this.initPromise;

    this.initPromise = this.doInit();
    return this.initPromise;
  }

  private async doInit(): Promise<void> {
    if (this.disposed) return;

    const rawCtx = Tone.getContext().rawContext as AudioContext;
    this.rawCtx = rawCtx;

    // Pure Linear Non-Clipping Master Bus:
    // masterGain -> warmFilter (7kHz LP, Q=0.5) -> masterAnalyser -> destination
    this.masterGain = rawCtx.createGain();
    this.masterGain.gain.value = this.masterMuted ? 0.0001 : 0.85;

    this.warmFilter = rawCtx.createBiquadFilter();
    this.warmFilter.type = 'lowpass';
    this.warmFilter.frequency.value = 7000;
    this.warmFilter.Q.value = 0.5;

    this.masterAnalyser = rawCtx.createAnalyser();
    this.masterAnalyser.fftSize = 512;
    this.analyserBuf = new Float32Array(new ArrayBuffer(this.masterAnalyser.fftSize * 4));

    this.masterGain.connect(this.warmFilter);
    this.warmFilter.connect(this.masterAnalyser);
    this.masterAnalyser.connect(rawCtx.destination);

    // Gentle SFX bus into masterGain
    this.sfxGain = rawCtx.createGain();
    this.sfxGain.gain.value = 0.65;
    this.sfxGain.connect(this.masterGain);

    // Tone.getTransport() is used ONLY as our lightweight master clock / scheduler
    const transport = Tone.getTransport();
    transport.bpm.value = this.currentBpm;
    transport.timeSignature = this.beatsPerBar;
    transport.loop = true;
    transport.loopStart = 0;
    transport.loopEnd = `${this.loopBars}m`;

    // Initialize creature channels (NO running source nodes until unlocked & audible!)
    const loadPromises: Promise<void>[] = [];
    for (const c of this.roster.creatures) {
      const gainNode = rawCtx.createGain();
      gainNode.gain.value = 0.0001;
      gainNode.connect(this.masterGain);

      const url = resolveAudioUrl(c.audioStem);
      const ch: CreatureChannel = {
        id: c.id,
        url,
        buffer: null,
        gainNode,
        activeSource: null,
        stopTimerId: null,
        loaded: false,
        placed: false,
        queued: false,
        muted: false,
        solo: false,
        level: 1,
        energy: 0,
        scheduledQueueEventId: null,
        fallbackQueueTimerId: null,
      };
      this.channels.set(c.id, ch);

      // Fetch & decode ONCE into a clean AudioBuffer
      loadPromises.push(
        this.fetchAndDecode(url)
          .then((buf) => {
            if (this.disposed || !buf) return;
            ch.buffer = buf;
            ch.loaded = true;
            this.reconcileChannelAudio(ch, false);
          })
          .catch((err) => {
            console.warn(`[SoundEngine] Failed to load stem "${c.id}" (${url}):`, err);
          })
      );
    }

    // Fetch & decode SFX ONCE
    for (const sfxName of SFX_NAMES) {
      const sfxUrl = resolveAudioUrl(`assets/audio/sfx/${sfxName}.m4a`);
      loadPromises.push(
        this.fetchAndDecode(sfxUrl)
          .then((buf) => {
            if (this.disposed || !buf) return;
            this.sfxBuffers.set(sfxName, buf);
          })
          .catch((err) => {
            console.warn(`[SoundEngine] Failed to load SFX "${sfxName}":`, err);
          })
      );
    }

    this.scheduleTransportBeat();
    this.initialized = true;

    if (this.pendingPlacedCreatures.length > 0) {
      this.syncPlacedCreatures(this.pendingPlacedCreatures, false);
    }

    await Promise.allSettled(loadPromises);

    if (this.unlocked && !this.disposed) {
      this.reconcileAllChannels();
    }
  }

  private async fetchAndDecode(url: string): Promise<AudioBuffer | null> {
    if (!this.rawCtx || this.disposed) return null;
    const res = await fetch(url);
    if (!res.ok) {
      throw new Error(`HTTP ${res.status} for ${url}`);
    }
    const ct = (res.headers.get('content-type') || '').toLowerCase();
    if (ct.includes('text/html')) {
      throw new Error(`Unexpected text/html response for ${url}`);
    }
    const arr = await res.arrayBuffer();
    if (this.disposed || !this.rawCtx) return null;
    return await this.rawCtx.decodeAudioData(arr);
  }

  private scheduleTransportBeat(): void {
    const transport = Tone.getTransport();
    if (this.beatEventId !== null) {
      transport.clear(this.beatEventId);
    }

    // 16th-note clock drives envelope telemetry & beat callbacks (NO audio restarts!)
    this.beatEventId = transport.scheduleRepeat(
      (time) => {
        if (this.disposed) return;
        const pos = this.getSongPosition();
        this.updateEnergiesAndPeak();

        const ev: BeatEvent = {
          bar: pos.bar,
          beat: pos.beat,
          sixteenth: pos.sixteenth,
          stepIndex: pos.stepIndex,
          time,
          bpm: this.currentBpm,
        };
        for (const cb of this.beatListeners) {
          try {
            cb(ev);
          } catch (e) {
            console.warn('[SoundEngine] Beat listener error:', e);
          }
        }
      },
      '16n',
      0
    );
  }

  private hasAnySolo(): boolean {
    for (const ch of this.channels.values()) {
      if (ch.placed && ch.solo) return true;
    }
    return false;
  }

  private shouldChannelBeAudible(ch: CreatureChannel, anySolo?: boolean): boolean {
    if (this.disposed || !this.unlocked || this.masterMuted) return false;
    if (!this.transportStarted && this.getTransportState() !== 'started') return false;
    if (!ch.loaded || !ch.buffer || !ch.placed || ch.queued || ch.muted) return false;
    const soloActive = anySolo !== undefined ? anySolo : this.hasAnySolo();
    return !soloActive || ch.solo;
  }

  private computeChannelTargetGain(ch: CreatureChannel): number {
    // Gentle presence bump per level (clamped cleanly so linear sum never clips!)
    const levelBoost = 1.0 + Math.min(9, Math.max(0, ch.level - 1)) * 0.018;
    return Math.min(1.08, levelBoost);
  }

  private computeMasterTargetGain(): number {
    if (this.masterMuted) return 0.0001;
    const activeCount = Math.max(1, this.getActiveVoices().length);
    // Conservative makeup gain: since full 13-stem sum is -3.25 dBFS, peak NEVER clips!
    return Math.min(1.18, Math.max(0.85, 0.85 * Math.sqrt(3.0 / activeCount)));
  }

  private rampGainLinear(param: AudioParam, target: number, rampSec: number): void {
    if (!this.rawCtx) {
      param.value = target;
      return;
    }
    const now = this.rawCtx.currentTime;
    try {
      param.cancelScheduledValues(now);
      param.setValueAtTime(param.value, now);
      param.linearRampToValueAtTime(target, now + Math.max(0.004, rampSec));
    } catch {
      param.value = target;
    }
  }

  private updateMasterGainRamp(rampSec = 0.06): void {
    if (!this.masterGain) return;
    this.rampGainLinear(this.masterGain.gain, this.computeMasterTargetGain(), rampSec);
  }

  private stopChannelSource(ch: CreatureChannel): void {
    if (ch.stopTimerId !== null) {
      window.clearTimeout(ch.stopTimerId);
      ch.stopTimerId = null;
    }
    const src = ch.activeSource;
    if (src) {
      ch.activeSource = null;
      try {
        src.onended = null;
        src.stop();
      } catch {
        // Already stopped
      }
      try {
        src.disconnect();
      } catch {
        // Already disconnected
      }
    }
  }

  private startChannelSource(ch: CreatureChannel, offsetFrac?: number): void {
    if (!this.rawCtx || !ch.buffer || !ch.gainNode || this.disposed) return;

    // Guarantee <= 1 active AudioBufferSourceNode per creature ALWAYS!
    this.stopChannelSource(ch);

    const frac = offsetFrac !== undefined ? offsetFrac : this.getCurrentLoopFraction();
    const safeLoopEnd = Math.min(this.baseLoopDurationSec, Math.max(0.1, ch.buffer.duration - 0.005));
    const offsetSec = Math.max(0, Math.min(safeLoopEnd - 0.005, frac * safeLoopEnd));
    const rate = this.currentBpm / this.baseBpm;
    const now = this.rawCtx.currentTime;

    const src = this.rawCtx.createBufferSource();
    src.buffer = ch.buffer;
    src.loop = true;
    src.loopStart = 0;
    src.loopEnd = safeLoopEnd;
    src.playbackRate.value = rate;
    src.connect(ch.gainNode);

    ch.activeSource = src;

    try {
      ch.gainNode.gain.cancelScheduledValues(now);
      ch.gainNode.gain.setValueAtTime(0.0001, now);
      src.start(now + 0.012, offsetSec);
      ch.gainNode.gain.linearRampToValueAtTime(this.computeChannelTargetGain(ch), now + 0.045);
    } catch (err) {
      console.warn(`[SoundEngine] Failed to start source "${ch.id}":`, err);
      this.stopChannelSource(ch);
    }
  }

  private reconcileChannelAudio(ch: CreatureChannel, anySolo?: boolean): void {
    if (!this.rawCtx || !ch.gainNode) return;
    const audible = this.shouldChannelBeAudible(ch, anySolo);

    if (audible) {
      if (ch.stopTimerId !== null) {
        window.clearTimeout(ch.stopTimerId);
        ch.stopTimerId = null;
      }
      if (!ch.activeSource) {
        this.startChannelSource(ch);
      } else {
        // Already running cleanly — just update gain smoothly!
        ch.activeSource.playbackRate.value = this.currentBpm / this.baseBpm;
        this.rampGainLinear(ch.gainNode.gain, this.computeChannelTargetGain(ch), 0.035);
      }
    } else if (ch.activeSource) {
      // Smooth 35ms fade-out, then hard stop & disconnect at 50ms so zero silent sources burn CPU!
      this.rampGainLinear(ch.gainNode.gain, 0.0001, 0.035);
      if (ch.stopTimerId === null) {
        ch.stopTimerId = window.setTimeout(() => {
          ch.stopTimerId = null;
          if (!this.shouldChannelBeAudible(ch)) {
            this.stopChannelSource(ch);
          }
        }, 50);
      }
    }
  }

  private reconcileAllChannels(): void {
    const anySolo = this.hasAnySolo();
    for (const ch of this.channels.values()) {
      this.reconcileChannelAudio(ch, anySolo);
    }
    this.updateMasterGainRamp(0.06);
  }

  private updateWarmthForBpm(bpm: number): void {
    if (!this.warmFilter || !this.rawCtx) return;
    // Keep everything silky warm: 7.0 kHz @ 108 BPM -> 6.0 kHz @ 126 BPM
    const ratio = Math.max(0, Math.min(1, (bpm - this.baseBpm) / 18));
    const targetHz = 7000 - ratio * 1000;
    try {
      this.warmFilter.frequency.setTargetAtTime(targetHz, this.rawCtx.currentTime, 0.08);
    } catch {
      this.warmFilter.frequency.value = targetHz;
    }
  }

  async unlock(): Promise<void> {
    if (this.disposed) return;
    if (!this.initialized) {
      const initTask = this.init();
      try {
        await Tone.start();
        const raw = Tone.getContext().rawContext as AudioContext | undefined;
        if (raw && raw.state === 'suspended') {
          await raw.resume();
        }
      } catch (err) {
        console.warn('[SoundEngine] AudioContext unlock deferred:', err);
      }
      await initTask;
    } else {
      try {
        await Tone.start();
        const raw = Tone.getContext().rawContext as AudioContext | undefined;
        if (raw && raw.state === 'suspended') {
          await raw.resume();
        }
      } catch (err) {
        console.warn('[SoundEngine] AudioContext resume deferred:', err);
      }
    }

    this.unlocked = true;
    const transport = Tone.getTransport();
    if (transport.state !== 'started') {
      transport.start();
      this.songPhaseOffsetFrac = 0;
      this.songOriginCtxTime = this.rawCtx?.currentTime ?? 0;
    }
    this.transportStarted = true;

    this.reconcileAllChannels();
    if (this.unlockReconcileTimer !== null) {
      window.clearTimeout(this.unlockReconcileTimer);
    }
    this.unlockReconcileTimer = window.setTimeout(() => {
      this.unlockReconcileTimer = null;
      if (!this.disposed && this.unlocked) {
        this.reconcileAllChannels();
      }
    }, 40);
  }

  isUnlocked(): boolean {
    return this.unlocked;
  }

  getTransportState(): 'stopped' | 'started' | 'paused' {
    if (!this.initialized) return 'stopped';
    const state = Tone.getTransport().state;
    if (state === 'started' || state === 'paused') return state;
    return this.transportStarted ? 'started' : 'stopped';
  }

  getBpm(): number {
    return this.currentBpm;
  }

  setBpm(bpm: number): void {
    const clamped = Math.max(72, Math.min(160, Math.round(bpm)));
    if (clamped === this.currentBpm) return;

    // Capture exact phase BEFORE updating BPM so all audible stems re-anchor in lockstep
    const frac = this.getCurrentLoopFraction();
    this.currentBpm = clamped;
    this.songPhaseOffsetFrac = frac;
    this.songOriginCtxTime = this.rawCtx ? this.rawCtx.currentTime : 0;

    if (!this.initialized) return;

    Tone.getTransport().bpm.value = clamped;
    this.updateWarmthForBpm(clamped);

    // Re-anchor ONLY audible active sources cleanly (never starts silent/muted stems!)
    const anySolo = this.hasAnySolo();
    for (const ch of this.channels.values()) {
      if (this.shouldChannelBeAudible(ch, anySolo)) {
        this.startChannelSource(ch, frac);
      }
    }
    this.updateMasterGainRamp(0.06);
  }

  setDanceParty(enabled: boolean): void {
    this.danceParty = enabled;
    if (this.surpriseTimer !== null) {
      window.clearTimeout(this.surpriseTimer);
      this.surpriseTimer = null;
    }
    this.setBpm(enabled ? this.dancePartyBpm : this.baseBpm);
    if (enabled) {
      this.playSfx('party');
    }
  }

  triggerSurpriseJam(): void {
    this.playSfx('party');
    if (this.surpriseTimer !== null) {
      window.clearTimeout(this.surpriseTimer);
    }
    const prevBpm = this.danceParty ? this.dancePartyBpm : this.baseBpm;
    this.setBpm(Math.min(126, prevBpm + 8));

    if (this.getActiveVoices().length === 0) {
      this.unmuteAll();
    }

    this.surpriseTimer = window.setTimeout(() => {
      this.surpriseTimer = null;
      if (!this.disposed) {
        this.setBpm(this.danceParty ? this.dancePartyBpm : this.baseBpm);
      }
    }, 6000);
  }

  setMasterMuted(muted: boolean): void {
    this.masterMuted = muted;
    this.reconcileAllChannels();
  }

  isMasterMuted(): boolean {
    return this.masterMuted;
  }

  syncPlacedCreatures(creatures: PlacedCreature[], quantizeNew = false): void {
    this.pendingPlacedCreatures = creatures;
    if (!this.initialized) return;

    const placedMap = new Map<string, PlacedCreature>();
    for (const c of creatures) {
      if (!c.stored) {
        placedMap.set(c.id, c);
      }
    }

    const transportRunning =
      this.unlocked && Tone.getTransport().state === 'started';

    for (const [id, ch] of this.channels.entries()) {
      const placed = placedMap.get(id);
      if (!placed) {
        this.cancelScheduledQueue(ch);
        ch.placed = false;
        ch.queued = false;
        ch.muted = false;
        ch.solo = false;
        continue;
      }

      const wasPlaced = ch.placed;
      ch.placed = true;
      ch.muted = placed.muted;
      ch.solo = placed.solo;
      ch.level = placed.level;

      if (!wasPlaced && quantizeNew && transportRunning) {
        this.queueChannelForNextBar(ch);
      } else if (!wasPlaced) {
        this.cancelScheduledQueue(ch);
        ch.queued = false;
      } else if (ch.queued && !transportRunning) {
        this.commitQueuedChannel(ch, false);
      }
    }

    this.reconcileAllChannels();
  }

  private commitQueuedChannel(ch: CreatureChannel, playConfirmSfx = true): void {
    this.cancelScheduledQueue(ch);
    if (this.disposed || !ch.placed || !ch.queued) return;
    ch.queued = false;
    this.reconcileChannelAudio(ch);
    this.updateMasterGainRamp(0.06);
    if (playConfirmSfx) {
      this.playSfx('place');
    }
    for (const cb of this.queueListeners) {
      try {
        cb(ch.id);
      } catch (e) {
        console.warn('[SoundEngine] Queue listener error:', e);
      }
    }
  }

  private queueChannelForNextBar(ch: CreatureChannel): void {
    this.cancelScheduledQueue(ch);
    ch.queued = true;
    this.reconcileChannelAudio(ch);

    const transport = Tone.getTransport();
    ch.scheduledQueueEventId = transport.scheduleOnce(() => {
      ch.scheduledQueueEventId = null;
      this.commitQueuedChannel(ch, true);
    }, '@1m');

    // Safe wall-clock fallback so throttled/headless contexts never stick on "NEXT BAR ♪"
    const barMs = (this.beatsPerBar * 60_000) / Math.max(60, this.currentBpm);
    ch.fallbackQueueTimerId = window.setTimeout(() => {
      ch.fallbackQueueTimerId = null;
      this.commitQueuedChannel(ch, true);
    }, Math.max(250, Math.round(barMs + 250)));
  }

  private cancelScheduledQueue(ch: CreatureChannel): void {
    if (ch.scheduledQueueEventId !== null) {
      try {
        Tone.getTransport().clear(ch.scheduledQueueEventId);
      } catch {
        // Already fired
      }
      ch.scheduledQueueEventId = null;
    }
    if (ch.fallbackQueueTimerId !== null) {
      window.clearTimeout(ch.fallbackQueueTimerId);
      ch.fallbackQueueTimerId = null;
    }
  }

  setCreatureMuted(id: string, muted: boolean): void {
    const ch = this.channels.get(id);
    if (!ch) return;
    ch.muted = muted;
    this.reconcileChannelAudio(ch);
    this.updateMasterGainRamp(0.06);
  }

  setCreatureSolo(id: string, solo: boolean): void {
    const ch = this.channels.get(id);
    if (!ch) return;
    ch.solo = solo;
    this.reconcileAllChannels();
  }

  setCreatureLevel(id: string, level: number): void {
    const ch = this.channels.get(id);
    if (!ch) return;
    ch.level = Math.max(1, level);
    this.reconcileChannelAudio(ch);
  }

  unmuteAll(): void {
    for (const ch of this.channels.values()) {
      ch.muted = false;
      ch.solo = false;
    }
    this.reconcileAllChannels();
  }

  getActiveVoices(): string[] {
    const anySolo = this.hasAnySolo();
    const active: string[] = [];
    for (const ch of this.channels.values()) {
      if (ch.placed && !ch.queued && !ch.muted && (!anySolo || ch.solo)) {
        active.push(ch.id);
      }
    }
    return active;
  }

  getActiveSourceCount(): number {
    let count = 0;
    for (const ch of this.channels.values()) {
      if (ch.activeSource !== null) count++;
    }
    return count;
  }

  getSongPosition(): SongPosition {
    const running = this.unlocked && this.getTransportState() === 'started';
    const frac = this.getCurrentLoopFraction();
    const stepFloat = frac * this.totalSteps;
    const stepIndex = Math.floor(stepFloat) % this.totalSteps;
    const bar = Math.floor(stepIndex / this.stepsPerBar) % this.loopBars;
    const stepInBar = stepIndex % this.stepsPerBar;
    const beat = Math.floor(stepInBar / 4);
    const sixteenth = stepInBar % 4;
    const beatFloat = frac * (this.loopBars * this.beatsPerBar);
    return {
      bar,
      beat,
      sixteenth,
      stepIndex,
      stepFloat,
      beatFloat,
      running,
    };
  }

  private sampleEnvelopeEnergy(id: string, stepIndex: number): number {
    const entry = stemEnvelopes.creatures?.[id];
    if (!entry || !entry.steps || entry.steps.length === 0) return 0;
    const idx = ((stepIndex % entry.steps.length) + entry.steps.length) % entry.steps.length;
    return entry.steps[idx] ?? 0;
  }

  private updateEnergiesAndPeak(): void {
    this.readTimeDomainPeakDb();

    const pos = this.getSongPosition();
    const anySolo = this.hasAnySolo();
    for (const ch of this.channels.values()) {
      const audible = this.shouldChannelBeAudible(ch, anySolo);
      if (!audible || !pos.running) {
        ch.energy = 0;
        continue;
      }
      const envVal = this.sampleEnvelopeEnergy(ch.id, pos.stepIndex);
      if (envVal <= 0.001) {
        // Silent rest bar -> drop smoothly to 0 so character rests calmly!
        ch.energy *= 0.45;
        if (ch.energy < 0.01) ch.energy = 0;
      } else {
        ch.energy = envVal > ch.energy ? envVal * 0.72 + ch.energy * 0.28 : envVal * 0.35 + ch.energy * 0.65;
      }
    }
  }

  private readTimeDomainPeakDb(): number {
    if (!this.masterAnalyser || !this.analyserBuf || !this.unlocked) {
      return this.latestPeakDb;
    }
    try {
      this.masterAnalyser.getFloatTimeDomainData(this.analyserBuf);
      let maxAbs = 0;
      for (let i = 0; i < this.analyserBuf.length; i++) {
        const a = Math.abs(this.analyserBuf[i]);
        if (a > maxAbs) maxAbs = a;
      }
      const db = maxAbs <= 1e-6 ? -96 : 20 * Math.log10(maxAbs);
      if (Number.isFinite(db)) {
        this.latestPeakDb = Math.max(-96, Math.min(6, db));
      }
    } catch {
      // Ignore transient analyser read issues
    }
    return this.latestPeakDb;
  }

  getVoiceStatuses(): VoiceStatus[] {
    const anySolo = this.hasAnySolo();
    const pos = this.getSongPosition();
    const out: VoiceStatus[] = [];
    for (const ch of this.channels.values()) {
      const active = ch.placed && !ch.queued && !ch.muted && (!anySolo || ch.solo);
      const energy =
        active && this.unlocked && !this.masterMuted && pos.running
          ? this.sampleEnvelopeEnergy(ch.id, pos.stepIndex)
          : 0;
      out.push({
        id: ch.id,
        active,
        queued: ch.queued,
        muted: ch.muted,
        solo: ch.solo,
        level: ch.level,
        energy,
      });
    }
    return out;
  }

  getVoiceEnergy(id: string): number {
    const ch = this.channels.get(id);
    if (!ch) return 0;
    const pos = this.getSongPosition();
    if (!pos.running || !this.shouldChannelBeAudible(ch)) return 0;
    return this.sampleEnvelopeEnergy(id, pos.stepIndex);
  }

  getPeakDb(): number {
    return this.readTimeDomainPeakDb();
  }

  getLoadedStemIds(): string[] {
    const ids: string[] = [];
    for (const ch of this.channels.values()) {
      if (ch.loaded) ids.push(ch.id);
    }
    return ids;
  }

  playSfx(name: SfxName): void {
    if (this.disposed || this.masterMuted || !this.unlocked || !this.rawCtx || !this.sfxGain) return;
    const buf = this.sfxBuffers.get(name);
    if (!buf) return;
    try {
      const src = this.rawCtx.createBufferSource();
      src.buffer = buf;
      src.connect(this.sfxGain);
      src.onended = () => {
        try {
          src.disconnect();
        } catch {
          // Ignore
        }
      };
      src.start(this.rawCtx.currentTime + 0.004);
    } catch {
      // Ignore rapid retrigger edge cases
    }
  }

  onBeat(cb: (ev: BeatEvent) => void): () => void {
    this.beatListeners.add(cb);
    return () => {
      this.beatListeners.delete(cb);
    };
  }

  onQueueCommitted(cb: (creatureId: string) => void): () => void {
    this.queueListeners.add(cb);
    return () => {
      this.queueListeners.delete(cb);
    };
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;

    if (this.surpriseTimer !== null) {
      window.clearTimeout(this.surpriseTimer);
      this.surpriseTimer = null;
    }
    if (this.unlockReconcileTimer !== null) {
      window.clearTimeout(this.unlockReconcileTimer);
      this.unlockReconcileTimer = null;
    }

    const transport = Tone.getTransport();
    if (this.beatEventId !== null) {
      transport.clear(this.beatEventId);
      this.beatEventId = null;
    }

    for (const ch of this.channels.values()) {
      this.cancelScheduledQueue(ch);
      this.stopChannelSource(ch);
      try {
        ch.gainNode?.disconnect();
      } catch {
        // Ignore
      }
      ch.gainNode = null;
      ch.buffer = null;
    }
    this.channels.clear();
    this.sfxBuffers.clear();

    try {
      this.sfxGain?.disconnect();
      this.masterGain?.disconnect();
      this.warmFilter?.disconnect();
      this.masterAnalyser?.disconnect();
    } catch {
      // Ignore
    }

    this.beatListeners.clear();
    this.queueListeners.clear();
  }
}
