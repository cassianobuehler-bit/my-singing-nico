import type { CreatureConfig, GameStateSnapshot, MusicalElement, PlacedCreature } from '../types';

export function escapeHtml(str: string): string {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function assetUrl(relativePath: string): string {
  if (!relativePath) return '';
  if (/^(?:https?:|data:|blob:|\.\/|\/)/.test(relativePath)) {
    return relativePath;
  }
  return `./${relativePath}`;
}

export function formatNumber(value: number): string {
  const n = Math.floor(Number.isFinite(value) ? value : 0);
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`;
  if (n >= 10_000) return `${(n / 1_000).toFixed(1).replace(/\.0$/, '')}k`;
  return n.toLocaleString('en-US');
}

export function formatCountdown(msRemaining: number): string {
  const totalSec = Math.max(0, Math.ceil(msRemaining / 1000));
  if (totalSec <= 0) return 'READY!';
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  if (mins > 0) {
    return `${mins}:${secs.toString().padStart(2, '0')}`;
  }
  return `${secs}s`;
}

export function getFeedCost(cfg: CreatureConfig, level: number): number {
  return cfg.feedCostBase + Math.floor(Math.max(0, level - 1) * 1.2);
}

export function getDecorationBonusPercent(
  snap: GameStateSnapshot,
  decorationLookup: Map<string, number>
): number {
  let bonus = 0;
  for (const dec of snap.decorations) {
    bonus += decorationLookup.get(dec.decorationId) ?? 0;
  }
  return bonus;
}

export function getCycleCoins(
  cfg: CreatureConfig,
  placed: PlacedCreature | undefined,
  decorationBonusPct = 0
): number {
  const level = placed?.level ?? 1;
  const base = cfg.coinPerCycle * (1 + (level - 1) * 0.25);
  return Math.max(1, Math.round(base * (1 + decorationBonusPct / 100)));
}

export const ELEMENT_META: Record<
  MusicalElement,
  { label: string; bg: string; border: string; text: string }
> = {
  vocal: {
    label: 'Vocal',
    bg: '#fff0d4',
    border: '#f59e0b',
    text: '#9a5200',
  },
  groove: {
    label: 'Groove',
    bg: '#d7fbf6',
    border: '#14b8a6',
    text: '#0d6860',
  },
  harmony: {
    label: 'Harmony',
    bg: '#f2e8ff',
    border: '#a855f7',
    text: '#61279b',
  },
  percussion: {
    label: 'Beats',
    bg: '#ffe3ee',
    border: '#ec4899',
    text: '#9d174d',
  },
};

export function getEffectiveAudible(placed: PlacedCreature, allPlaced: PlacedCreature[]): boolean {
  if (placed.stored) return false;
  const anySolo = allPlaced.some((c) => !c.stored && c.solo);
  if (anySolo) return placed.solo && !placed.muted;
  return !placed.muted;
}

export function getSafeInitials(name: string): string {
  return name.trim().slice(0, 2).toUpperCase() || '♪';
}
