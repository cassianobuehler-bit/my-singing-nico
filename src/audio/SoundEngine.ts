import * as Tone from 'tone';
import type {
  BeatEvent,
  ISoundEngine,
  PlacedCreature,
  RosterConfig,
  SfxName,
  VoiceStatus,
} from '../types';

/**
 * Optional Custom Family Audio Hook:
 * Drop custom family recordings (e.g. `./family_audio/nicolas.m4a` or copied to
 * `public/assets/audio/custom/<id>.m4a`) and swap `resolveStemUrl(id, defaultUrl)`
 * below to layer or replace any synthesized stem seamlessly on the same master clock!
 */
function resolveStemUrl(defaultPath: string): string {
  // Always keep relative paths so Vite base './' and Capacitor bundles load cleanly.
  const cleaned = defaultPath.replace(/^\.?\//, '');
  return `./${cleaned}`;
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

// Matches the 16-bar progression in scripts/generate_audio.py (C major / F lydian touch)
const BAR_HARMONY_NOTES: string[][] = [
  ['C5', 'E5', 'G5'], // 1: Cmaj7
  ['A4', 'C5', 'E5'], // 2: Am7
  ['F4', 'A4', 'C5'], // 3: Fmaj7
  ['G4', 'B4', 'E5'], // 4: G6
  ['C5', 'E5', 'G5'], // 5: Cmaj7
  ['E4', 'G4', 'B4'], // 6: Em7
  ['F4', 'A4', 'C5'], // 7: Fmaj7
  ['G4', 'B4', 'D5'], // 8: G7
  ['F4', 'A4', 'E5'], // 9: Fmaj7 (chorus)
  ['G4', 'B4', 'E5'], // 10: G6
  ['E4', 'G4', 'B4'], // 11: Em7
  ['A4', 'C5', 'G5'], // 12: Am7
  ['D4', 'F4', 'A4'], // 13: Dm7
  ['E4', 'G4', 'B4'], // 14: Em7
  ['F4', 'A4', 'C5'], // 15: Fmaj7
  ['G4', 'B4', 'E5'], // 16: G13
];

interface CreatureChannel {
  id: string;
  url: string;
  player: Tone.Player;
  gain: Tone.Gain;
  meter: Tone.Meter;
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
  private readonly loopBars: number;
  private readonly baseLoopDurationSec: number;

  private masterGain: Tone.Gain | null = null;
  private warmthFilter: Tone.Filter | null = null;
  private compressor: Tone.Compressor | null = null;
  private limiter: Tone.Limiter | null = null;
  private masterMeter: Tone.Meter | null = null;
  private harmonySynth: Tone.PolySynth | null = null;
  private harmonyGain: Tone.Gain | null = null;

  private channels = new Map<string, CreatureChannel>();
  private sfxPlayers = new Map<SfxName, Tone.Player>();
  private sfxGain: Tone.Gain | null = null;

  private beatListeners = new Set<(ev: BeatEvent) => void>();
  private queueListeners = new Set<(creatureId: string) => void>();

  private initialized = false;
  private initPromise: Promise<void> | null = null;
  private unlocked = false;
  private stemsStarted = false;
  private masterMuted = false;
  private currentBpm: number;
  private danceParty = false;
  private surpriseTimer: number | null = null;
  private beatEventId: number | null = null;
  private loopAnchorEventId: number | null = null;
  private latestPeakDb = -90;
  private pendingPlacedCreatures: PlacedCreature[] = [];
  private disposed = false;

  constructor(roster: RosterConfig) {
    this.roster = roster;
    this.baseBpm = roster.bpm || 108;
    this.dancePartyBpm = roster.dancePartyBpm || 118;
    this.loopBars = roster.loopBars || 16;
    this.currentBpm = this.baseBpm;
    this.baseLoopDurationSec =
      (this.loopBars * (roster.timeSignature?.[0] || 4) * 60) / this.baseBpm;
  }

  async init(): Promise<void> {
    if (this.initialized) return;
    if (this.initPromise) return this.initPromise;

    this.initPromise = this.doInit();
    return this.initPromise;
  }

  private async doInit(): Promise<void> {
    if (this.disposed) return;

    // Master bus: masterGain -> warm tonal shelf/lowpass -> gentle Compressor -> Limiter(-1) -> Meter -> Destination
    this.masterMeter = new Tone.Meter({ normalRange: false, smoothing: 0.72 });
    this.limiter = new Tone.Limiter(-1);
    this.compressor = new Tone.Compressor({
      threshold: -14,
      ratio: 2.8,
      attack: 0.015,
      release: 0.16,
      knee: 6,
    });
    // Gentle silky lowpass keeps Dance Party's +1.5st pitch lift bright & warm, never shrill
    this.warmthFilter = new Tone.Filter({
      type: 'lowpass',
      frequency: 14500,
      Q: 0.5,
      rolloff: -12,
    });
    this.masterGain = new Tone.Gain(this.masterMuted ? 0 : 0.92);

    this.masterGain.chain(
      this.warmthFilter,
      this.compressor,
      this.limiter,
      this.masterMeter,
      Tone.getDestination()
    );

    // Subtle sparkle harmony synth layered for creatures at level >= 3
    this.harmonyGain = new Tone.Gain(0.14).connect(this.masterGain);
    this.harmonySynth = new Tone.PolySynth(Tone.Synth, {
      oscillator: { type: 'triangle' },
      envelope: { attack: 0.02, decay: 0.25, sustain: 0.1, release: 0.45 },
    }).connect(this.harmonyGain);
    this.harmonySynth.maxPolyphony = 8;

    // SFX bus bypasses stem muting so UI feedback always sparkles when not master-muted
    this.sfxGain = new Tone.Gain(0.75).connect(this.masterGain);

    // Configure master transport
    const transport = Tone.getTransport();
    transport.bpm.value = this.currentBpm;
    transport.timeSignature = this.roster.timeSignature?.[0] || 4;
    transport.loop = true;
    transport.loopStart = 0;
    transport.loopEnd = `${this.loopBars}m`;

    // Build creature stem channels
    const loadPromises: Promise<void>[] = [];
    for (const c of this.roster.creatures) {
      const gain = new Tone.Gain(0).connect(this.masterGain);
      const meter = new Tone.Meter({ normalRange: false, smoothing: 0.65 });
      gain.connect(meter);

      const url = resolveStemUrl(c.audioStem);
      const player = new Tone.Player({
        url,
        loop: true,
        autostart: false,
        fadeIn: 0.015,
        fadeOut: 0.015,
      }).connect(gain);
      player.playbackRate = this.currentBpm / this.baseBpm;

      const ch: CreatureChannel = {
        id: c.id,
        url,
        player,
        gain,
        meter,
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

      loadPromises.push(
        player
          .load(url)
          .then(() => {
            if (this.disposed) return;
            ch.loaded = true;
            // Respect exact musical loop duration while staying safely inside decoded buffer length
            const bufDur = player.buffer?.duration ?? this.baseLoopDurationSec;
            player.loopStart = 0;
            player.loopEnd = Math.min(this.baseLoopDurationSec, Math.max(0.1, bufDur));
            if (this.stemsStarted && transport.state === 'started') {
              this.startSinglePlayerSynced(ch);
            }
          })
          .catch((err) => {
            console.warn(`[SoundEngine] Failed to load stem "${c.id}" (${url}):`, err);
          })
      );
    }

    // Load SFX buffers
    for (const sfxName of SFX_NAMES) {
      const sfxUrl = resolveStemUrl(`assets/audio/sfx/${sfxName}.m4a`);
      const sfxPlayer = new Tone.Player({
        url: sfxUrl,
        loop: false,
        autostart: false,
      }).connect(this.sfxGain);
      this.sfxPlayers.set(sfxName, sfxPlayer);

      loadPromises.push(
        sfxPlayer
          .load(sfxUrl)
          .then(() => undefined)
          .catch((err) => {
            console.warn(`[SoundEngine] Failed to load SFX "${sfxName}":`, err);
          })
      );
    }

    this.scheduleTransportCallbacks();
    this.initialized = true;

    // Apply any state synced before init() completed
    if (this.pendingPlacedCreatures.length > 0) {
      this.syncPlacedCreatures(this.pendingPlacedCreatures, false);
    }

    await Promise.allSettled(loadPromises);

    // If user unlocked before stems finished loading, start them now in lockstep
    if (this.unlocked && !this.disposed) {
      this.ensureStemsRunning();
    }
  }

  private scheduleTransportCallbacks(): void {
    const transport = Tone.getTransport();
    if (this.beatEventId !== null) {
      transport.clear(this.beatEventId);
    }
    if (this.loopAnchorEventId !== null) {
      transport.clear(this.loopAnchorEventId);
    }

    // 16th-note clock drives smooth energy telemetry + tight beat events for visuals
    this.beatEventId = transport.scheduleRepeat(
      (time) => {
        if (this.disposed) return;
        const pos = String(transport.position).split(':');
        const bar = parseInt(pos[0] || '0', 10) % this.loopBars;
        const beat = parseInt(pos[1] || '0', 10);
        const sixteenth = Math.floor(parseFloat(pos[2] || '0'));

        this.updateEnergiesAndPeak();

        // Trigger gentle sparkle harmony flair on bar downbeats & beat 3 for level >= 3 creatures
        if (sixteenth === 0 && (beat === 0 || beat === 2)) {
          this.triggerLevelHarmonyFlair(bar, beat, time);
        }

        const ev: BeatEvent = {
          bar,
          beat,
          sixteenth,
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

    // Re-anchor check on every 16-bar boundary so AAC stems stay sample-locked forever
    this.loopAnchorEventId = transport.scheduleRepeat(
      (time) => {
        if (this.disposed || !this.stemsStarted) return;
        this.resyncAllPlayers(0, time);
      },
      `${this.loopBars}m`,
      `${this.loopBars}m`
    );
  }

  private triggerLevelHarmonyFlair(bar: number, beat: number, time: number): void {
    if (!this.harmonySynth || this.masterMuted || this.getTransportState() !== 'started') return;
    const anySolo = this.hasAnySolo();
    let maxHarmonyLevel = 0;
    let harmonyCount = 0;
    for (const ch of this.channels.values()) {
      const audible = ch.placed && !ch.queued && !ch.muted && (!anySolo || ch.solo);
      if (audible && ch.level >= 3) {
        harmonyCount++;
        if (ch.level > maxHarmonyLevel) maxHarmonyLevel = ch.level;
      }
    }
    if (harmonyCount === 0) return;

    const chord = BAR_HARMONY_NOTES[bar % BAR_HARMONY_NOTES.length];
    const note = beat === 0 ? chord[2] : chord[1];
    const velocity = Math.min(0.45, 0.14 + (maxHarmonyLevel - 2) * 0.03 + harmonyCount * 0.015);
    try {
      this.harmonySynth.triggerAttackRelease(note, '8n', time, velocity);
    } catch {
      // Ignore transient scheduling edge cases
    }
  }

  private getCurrentLoopFraction(): number {
    const transport = Tone.getTransport();
    const curLoopDur =
      (this.loopBars * (this.roster.timeSignature?.[0] || 4) * 60) /
      Math.max(1, transport.bpm.value);
    if (curLoopDur <= 0) return 0;
    const mod = ((transport.seconds % curLoopDur) + curLoopDur) % curLoopDur;
    return Math.max(0, Math.min(0.9999, mod / curLoopDur));
  }

  private startSinglePlayerSynced(ch: CreatureChannel, when?: number): void {
    if (!ch.loaded || this.disposed) return;
    try {
      const frac = this.getCurrentLoopFraction();
      const offset = frac * (ch.player.loopEnd as number || this.baseLoopDurationSec);
      const startTime = when !== undefined ? when : Tone.now() + 0.015;
      ch.player.playbackRate = this.currentBpm / this.baseBpm;
      ch.player.stop(startTime);
      ch.player.start(startTime, offset);
    } catch (err) {
      console.warn(`[SoundEngine] Could not start stem "${ch.id}":`, err);
    }
  }

  private resyncAllPlayers(offsetFrac?: number, when?: number): void {
    if (this.disposed || Tone.getTransport().state !== 'started') return;
    const frac = offsetFrac !== undefined ? offsetFrac : this.getCurrentLoopFraction();
    const startTime = when !== undefined ? when : Tone.now() + 0.025;
    const rate = this.currentBpm / this.baseBpm;

    for (const ch of this.channels.values()) {
      if (!ch.loaded) continue;
      try {
        const dur = (ch.player.loopEnd as number) || this.baseLoopDurationSec;
        const offset = Math.max(0, Math.min(dur - 0.005, frac * dur));
        ch.player.playbackRate = rate;
        if (ch.player.state === 'started') {
          ch.player.restart(startTime, offset);
        } else {
          ch.player.start(startTime, offset);
        }
      } catch {
        // Safe guard if a player is mid-buffer transition
      }
    }
  }

  private ensureStemsRunning(): void {
    if (this.disposed) return;
    const transport = Tone.getTransport();
    if (transport.state !== 'started') {
      transport.start('+0.02');
    }
    if (!this.stemsStarted) {
      this.stemsStarted = true;
      this.resyncAllPlayers(this.getCurrentLoopFraction(), Tone.now() + 0.03);
    }
  }

  async unlock(): Promise<void> {
    if (this.disposed) return;
    if (!this.initialized) {
      // Kick off init in parallel with unlocking the AudioContext immediately on gesture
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
    this.ensureStemsRunning();
    this.applyAllChannelGains();
  }

  isUnlocked(): boolean {
    return this.unlocked;
  }

  getTransportState(): 'stopped' | 'started' | 'paused' {
    if (!this.initialized) return 'stopped';
    const state = Tone.getTransport().state;
    if (state === 'started' || state === 'paused') return state;
    return 'stopped';
  }

  getBpm(): number {
    return this.currentBpm;
  }

  private updateWarmthForBpm(bpm: number): void {
    if (!this.warmthFilter) return;
    // Gently soften ultra-high shimmer when pitch-shifted upward in Dance Party / Surprise Jam
    const ratio = Math.max(0, Math.min(1, (bpm - this.baseBpm) / 18));
    const targetHz = 14500 - ratio * 4500; // 14.5 kHz @ 108 BPM -> ~10.0 kHz @ 126 BPM
    try {
      this.warmthFilter.frequency.rampTo(targetHz, 0.18);
    } catch {
      this.warmthFilter.frequency.value = targetHz;
    }
  }

  setBpm(bpm: number): void {
    const clamped = Math.max(72, Math.min(160, Math.round(bpm)));
    if (clamped === this.currentBpm) return;
    this.currentBpm = clamped;
    if (!this.initialized) return;

    this.updateWarmthForBpm(clamped);

    const frac = this.getCurrentLoopFraction();
    Tone.getTransport().bpm.value = clamped;
    if (this.stemsStarted && Tone.getTransport().state === 'started') {
      const now = Tone.now();
      const targetMaster = this.computeMasterTargetGain();
      // Click-free micro-crossfade across playbackRate re-anchor (108 <-> 118 BPM)
      if (this.masterGain && !this.masterMuted) {
        try {
          this.masterGain.gain.cancelScheduledValues(now);
          this.masterGain.gain.setValueAtTime(this.masterGain.gain.value, now);
          this.masterGain.gain.linearRampToValueAtTime(targetMaster * 0.25, now + 0.02);
          this.masterGain.gain.linearRampToValueAtTime(targetMaster, now + 0.085);
        } catch {
          // Fallback to direct re-anchor below
        }
      }
      // Re-anchor stems at the new playbackRate so zero drift accumulates across BPM shifts
      this.resyncAllPlayers(frac, now + 0.025);
    } else {
      const rate = clamped / this.baseBpm;
      for (const ch of this.channels.values()) {
        ch.player.playbackRate = rate;
      }
    }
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
    // Temporary joyful energy boost & tempo lift for ~6 seconds
    const prevBpm = this.danceParty ? this.dancePartyBpm : this.baseBpm;
    this.setBpm(Math.min(126, prevBpm + 8));

    // Unmute all placed creatures temporarily if everyone was muted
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

  private computeMasterTargetGain(): number {
    if (this.masterMuted) return 0;
    const activeCount = Math.max(1, this.getActiveVoices().length);
    // Gentle makeup gain so 1–2 starter creatures sound lush & loud, tapering smoothly
    // to 0.92 as the full 13-stem band joins in (Compressor + Limiter protect peaks).
    const makeup = Math.min(1.78, Math.max(0.92, 0.92 * Math.sqrt(5.2 / activeCount)));
    return makeup;
  }

  setMasterMuted(muted: boolean): void {
    this.masterMuted = muted;
    if (this.masterGain) {
      this.masterGain.gain.rampTo(this.computeMasterTargetGain(), 0.03);
    }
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
        // Removed or stored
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

      // Newly placed creature while Transport is playing -> queue cleanly on next bar boundary!
      if (!wasPlaced && quantizeNew && transportRunning) {
        this.queueChannelForNextBar(ch);
      } else if (!wasPlaced) {
        this.cancelScheduledQueue(ch);
        ch.queued = false;
      } else if (ch.queued && !transportRunning) {
        // Never leave a creature stuck queued when Transport is stopped/paused
        this.commitQueuedChannel(ch, false);
      }
    }

    this.applyAllChannelGains();
  }

  private commitQueuedChannel(ch: CreatureChannel, playConfirmSfx = true): void {
    this.cancelScheduledQueue(ch);
    if (this.disposed || !ch.placed || !ch.queued) return;
    ch.queued = false;
    this.applyChannelGain(ch, 0.04);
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
    ch.gain.gain.rampTo(0, 0.015);

    const transport = Tone.getTransport();
    ch.scheduledQueueEventId = transport.scheduleOnce(() => {
      ch.scheduledQueueEventId = null;
      this.commitQueuedChannel(ch, true);
    }, '@1m');

    // Safe wall-clock fallback so backgrounded tabs / headless AudioContext never leave
    // a creature stuck on "NEXT BAR ♪" beyond one full bar duration.
    const beatsPerBar = this.roster.timeSignature?.[0] || 4;
    const barMs = (beatsPerBar * 60_000) / Math.max(60, this.currentBpm);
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

  private hasAnySolo(): boolean {
    for (const ch of this.channels.values()) {
      if (ch.placed && ch.solo) return true;
    }
    return false;
  }

  private targetGainFor(ch: CreatureChannel, anySolo: boolean): number {
    if (!ch.placed || ch.queued || ch.muted) return 0;
    if (anySolo && !ch.solo) return 0;
    // Slight joyful presence boost as creatures level up (stays cleanly below clipping)
    const levelBoost = 1.0 + Math.min(9, Math.max(0, ch.level - 1)) * 0.025;
    return Math.min(1.18, levelBoost);
  }

  private applyChannelGain(ch: CreatureChannel, rampSec = 0.03): void {
    const anySolo = this.hasAnySolo();
    const target = this.targetGainFor(ch, anySolo);
    try {
      ch.gain.gain.rampTo(target, rampSec);
    } catch {
      ch.gain.gain.value = target;
    }
    if (this.masterGain) {
      this.masterGain.gain.rampTo(this.computeMasterTargetGain(), 0.08);
    }
  }

  private applyAllChannelGains(rampSec = 0.03): void {
    const anySolo = this.hasAnySolo();
    for (const ch of this.channels.values()) {
      const target = this.targetGainFor(ch, anySolo);
      try {
        ch.gain.gain.rampTo(target, rampSec);
      } catch {
        ch.gain.gain.value = target;
      }
    }
    if (this.masterGain) {
      this.masterGain.gain.rampTo(this.computeMasterTargetGain(), 0.08);
    }
  }

  setCreatureMuted(id: string, muted: boolean): void {
    const ch = this.channels.get(id);
    if (!ch) return;
    ch.muted = muted;
    this.applyChannelGain(ch, 0.03);
  }

  setCreatureSolo(id: string, solo: boolean): void {
    const ch = this.channels.get(id);
    if (!ch) return;
    ch.solo = solo;
    this.applyAllChannelGains(0.03);
  }

  setCreatureLevel(id: string, level: number): void {
    const ch = this.channels.get(id);
    if (!ch) return;
    ch.level = Math.max(1, level);
    this.applyChannelGain(ch, 0.04);
  }

  unmuteAll(): void {
    for (const ch of this.channels.values()) {
      ch.muted = false;
      ch.solo = false;
    }
    this.applyAllChannelGains(0.03);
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

  getVoiceStatuses(): VoiceStatus[] {
    const anySolo = this.hasAnySolo();
    const out: VoiceStatus[] = [];
    for (const ch of this.channels.values()) {
      const active = ch.placed && !ch.queued && !ch.muted && (!anySolo || ch.solo);
      out.push({
        id: ch.id,
        active,
        queued: ch.queued,
        muted: ch.muted,
        solo: ch.solo,
        level: ch.level,
        energy: ch.energy,
      });
    }
    return out;
  }

  private updateEnergiesAndPeak(): void {
    if (this.masterMeter) {
      const val = this.masterMeter.getValue();
      const db = Array.isArray(val) ? Math.max(...val) : val;
      if (Number.isFinite(db)) {
        this.latestPeakDb = Math.max(-96, Math.min(6, db));
      }
    }

    const anySolo = this.hasAnySolo();
    for (const ch of this.channels.values()) {
      const active = ch.placed && !ch.queued && !ch.muted && (!anySolo || ch.solo);
      if (!active || !this.unlocked || this.masterMuted) {
        ch.energy *= 0.72;
        if (ch.energy < 0.01) ch.energy = 0;
        continue;
      }
      const rawDb = ch.meter.getValue();
      const db = Array.isArray(rawDb) ? Math.max(...rawDb) : rawDb;
      // Map [-48 dB, -6 dB] -> [0, 1]
      const norm = Number.isFinite(db) ? Math.max(0, Math.min(1, (db + 48) / 42)) : 0;
      // Smooth attack / gentle fall so singing sprites bounce warmly to the REAL stem audio
      ch.energy = norm > ch.energy ? norm * 0.68 + ch.energy * 0.32 : norm * 0.25 + ch.energy * 0.75;
    }
  }

  getVoiceEnergy(id: string): number {
    const ch = this.channels.get(id);
    if (!ch) return 0;
    return ch.energy;
  }

  getPeakDb(): number {
    if (this.masterMeter && this.unlocked) {
      const val = this.masterMeter.getValue();
      const db = Array.isArray(val) ? Math.max(...val) : val;
      if (Number.isFinite(db)) {
        this.latestPeakDb = Math.max(-96, Math.min(6, db));
      }
    }
    return this.latestPeakDb;
  }

  getLoadedStemIds(): string[] {
    const ids: string[] = [];
    for (const ch of this.channels.values()) {
      if (ch.loaded) ids.push(ch.id);
    }
    return ids;
  }

  playSfx(name: SfxName): void {
    if (this.disposed || this.masterMuted || !this.unlocked) return;
    const player = this.sfxPlayers.get(name);
    if (!player || !player.loaded) return;
    try {
      player.stop();
      player.start(Tone.now() + 0.005);
    } catch {
      // Ignore rapid retrigger errors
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

    const transport = Tone.getTransport();
    if (this.beatEventId !== null) {
      transport.clear(this.beatEventId);
      this.beatEventId = null;
    }
    if (this.loopAnchorEventId !== null) {
      transport.clear(this.loopAnchorEventId);
      this.loopAnchorEventId = null;
    }

    for (const ch of this.channels.values()) {
      this.cancelScheduledQueue(ch);
      try {
        ch.player.stop();
        ch.player.dispose();
        ch.gain.dispose();
        ch.meter.dispose();
      } catch {
        // Best-effort cleanup
      }
    }
    this.channels.clear();

    for (const p of this.sfxPlayers.values()) {
      try {
        p.stop();
        p.dispose();
      } catch {
        // Best-effort cleanup
      }
    }
    this.sfxPlayers.clear();

    try {
      this.sfxGain?.dispose();
      this.harmonySynth?.dispose();
      this.harmonyGain?.dispose();
      this.masterGain?.dispose();
      this.warmthFilter?.dispose();
      this.compressor?.dispose();
      this.limiter?.dispose();
      this.masterMeter?.dispose();
    } catch {
      // Best-effort cleanup
    }

    this.beatListeners.clear();
    this.queueListeners.clear();
  }
}
