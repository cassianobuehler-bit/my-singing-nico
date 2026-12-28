export const WORLD_WIDTH = 1600;
export const WORLD_HEIGHT = 900;
export const WORLD_CX = 800;
export const WORLD_CY = 450;

export const ISLAND_CENTER_X = 800;
export const ISLAND_CENTER_Y = 515;
export const ISLAND_VISUAL_WIDTH = 1220;
export const ISLAND_VISUAL_HEIGHT = 650;

export interface PlacementPad {
  index: number;
  x: number;
  y: number;
  row: 'back' | 'mid' | 'front';
  isStage: boolean;
}

export type BuildingId = 'castle' | 'bakery' | 'nursery';

export interface BuildingSpot {
  id: BuildingId;
  label: string;
  x: number;
  y: number;
  width: number;
  height: number;
  hitRadius: number;
  assetKey: string;
  assetPath: string;
}

export const BUILDING_SPOTS: Record<BuildingId, BuildingSpot> = {
  castle: {
    id: 'castle',
    label: 'Band Castle',
    x: 800,
    y: 262,
    width: 268,
    height: 238,
    hitRadius: 112,
    assetKey: 'building_castle',
    assetPath: 'assets/island/castle.png',
  },
  bakery: {
    id: 'bakery',
    label: 'Bakery',
    x: 342,
    y: 382,
    width: 192,
    height: 168,
    hitRadius: 92,
    assetKey: 'building_bakery',
    assetPath: 'assets/island/bakery.png',
  },
  nursery: {
    id: 'nursery',
    label: 'Nursery',
    x: 1258,
    y: 382,
    width: 192,
    height: 168,
    hitRadius: 92,
    assetKey: 'building_nursery',
    assetPath: 'assets/island/nursery.png',
  },
};

/**
 * 20 well-spaced placement pads across the sunny floating island plateau.
 * Indices 0..12 match each family creature's `defaultPad` in `roster.json`.
 * Indices 13..19 host starter obstacles, starter decoration, and extra props.
 * Minimum pairwise distance across all pads & buildings is >= 100 world units.
 */
export const PLACEMENT_PADS: PlacementPad[] = [
  // Stage heart — Nico (hero), Dad, Frida
  { index: 0, x: 800, y: 518, row: 'mid', isStage: true },
  { index: 1, x: 640, y: 502, row: 'mid', isStage: true },
  { index: 2, x: 960, y: 502, row: 'mid', isStage: true },

  // Mid flanks
  { index: 3, x: 495, y: 540, row: 'mid', isStage: true },
  { index: 4, x: 1105, y: 540, row: 'mid', isStage: true },

  // Front singing arc
  { index: 5, x: 665, y: 608, row: 'front', isStage: true },
  { index: 6, x: 935, y: 608, row: 'front', isStage: true },
  { index: 7, x: 800, y: 642, row: 'front', isStage: true },

  // Outer wings
  { index: 8, x: 430, y: 468, row: 'mid', isStage: true },
  { index: 9, x: 1170, y: 468, row: 'mid', isStage: true },

  // Back choir arc
  { index: 10, x: 575, y: 412, row: 'back', isStage: true },
  { index: 11, x: 1025, y: 412, row: 'back', isStage: true },
  { index: 12, x: 800, y: 400, row: 'back', isStage: true },

  // Scenic edge & decoration/obstacle pads
  { index: 13, x: 350, y: 558, row: 'front', isStage: false },
  { index: 14, x: 1250, y: 558, row: 'front', isStage: false },
  { index: 15, x: 525, y: 642, row: 'front', isStage: false },
  { index: 16, x: 1075, y: 642, row: 'front', isStage: false },
  { index: 17, x: 485, y: 368, row: 'back', isStage: false },
  { index: 18, x: 1115, y: 368, row: 'back', isStage: false },
  { index: 19, x: 675, y: 368, row: 'back', isStage: false },
];

export const PAD_BY_INDEX = new Map<number, PlacementPad>(
  PLACEMENT_PADS.map((p) => [p.index, p]),
);

export function getPad(index: number): PlacementPad {
  return PAD_BY_INDEX.get(index) ?? PLACEMENT_PADS[0];
}

export interface CameraFraming {
  baseZoom: number;
  minZoom: number;
  maxZoom: number;
  centerX: number;
  centerY: number;
}

/**
 * Computes responsive camera framing for desktop (1280x720), mobile portrait
 * (390x844), and mobile landscape (844x390) so the entire island, Castle,
 * Bakery, and Nursery sit comfortably between the HUD top strip and bottom dock.
 */
export function computeCameraFraming(viewW: number, viewH: number): CameraFraming {
  const safeW = Math.max(240, viewW);
  const safeH = Math.max(240, viewH);
  const isPortrait = safeH > safeW * 1.05;
  const isCompactLandscape = !isPortrait && safeH <= 460;

  // Approximate HUD reserved margins in screen pixels
  const topReserve = isPortrait ? 92 : isCompactLandscape ? 48 : 74;
  const bottomReserve = isPortrait ? 84 : isCompactLandscape ? 54 : 92;
  const availH = Math.max(180, safeH - topReserve - bottomReserve);
  const availW = safeW * (isPortrait ? 0.97 : 0.94);

  // Logical bounds covering island + castle crown + bakery + nursery
  const contentW = isPortrait ? 1160 : 1240;
  const contentH = isPortrait ? 650 : 625;

  const zoomW = availW / contentW;
  const zoomH = availH / contentH;
  const baseZoom = Math.min(zoomW, zoomH);

  // Shift camera center slightly so the island settles vertically inside availH
  const verticalBiasScreenPx = (bottomReserve - topReserve) * 0.5;
  const centerY = 448 + verticalBiasScreenPx / Math.max(0.25, baseZoom);

  return {
    baseZoom,
    minZoom: baseZoom,
    maxZoom: Math.max(baseZoom * 2.1, 1.35),
    centerX: ISLAND_CENTER_X,
    centerY,
  };
}

export function clampCameraScroll(
  x: number,
  y: number,
  zoom: number,
  framing: CameraFraming,
): { x: number; y: number } {
  // When at base zoom, stay locked nicely around the framing center
  if (zoom <= framing.baseZoom * 1.03) {
    return { x: framing.centerX, y: framing.centerY };
  }
  const panSlack = (zoom - framing.baseZoom) / framing.baseZoom;
  const maxOffsetX = Math.min(480, 360 * panSlack + 90);
  const maxOffsetY = Math.min(260, 210 * panSlack + 60);
  return {
    x: Math.max(framing.centerX - maxOffsetX, Math.min(framing.centerX + maxOffsetX, x)),
    y: Math.max(framing.centerY - maxOffsetY, Math.min(framing.centerY + maxOffsetY, y)),
  };
}

export function findNearestPad(
  worldX: number,
  worldY: number,
  maxDist = 115,
): PlacementPad | null {
  let best: PlacementPad | null = null;
  let bestDist = maxDist;
  for (const pad of PLACEMENT_PADS) {
    const dx = pad.x - worldX;
    const dy = (pad.y - worldY) * 1.15; // slight isometric vertical weighting
    const d = Math.hypot(dx, dy);
    if (d < bestDist) {
      bestDist = d;
      best = pad;
    }
  }
  return best;
}
