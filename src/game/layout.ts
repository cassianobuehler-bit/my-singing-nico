export const WORLD_WIDTH = 1600;
export const WORLD_HEIGHT = 900;
export const WORLD_CX = 800;
export const WORLD_CY = 450;

export const ISLAND_CENTER_X = 800;
export const ISLAND_CENTER_Y = 520;
export const ISLAND_VISUAL_WIDTH = 1420;
export const ISLAND_VISUAL_HEIGHT = 780;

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
  labelOffsetY?: number;
  assetKey: string;
  assetPath: string;
}

export const BUILDING_SPOTS: Record<BuildingId, BuildingSpot> = {
  castle: {
    id: 'castle',
    label: 'Band Castle',
    x: 800,
    y: 272,
    width: 268,
    height: 238,
    hitRadius: 112,
    labelOffsetY: -124,
    assetKey: 'building_castle',
    assetPath: 'assets/island/castle.png',
  },
  bakery: {
    id: 'bakery',
    label: 'Bakery',
    x: 342,
    y: 412,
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
    y: 412,
    width: 192,
    height: 168,
    hitRadius: 92,
    assetKey: 'building_nursery',
    assetPath: 'assets/island/nursery.png',
  },
};

/**
 * 20 staggered placement pads arranged in a 3-tier amphitheater arc across
 * the sunny floating island plateau (1420x780 island footprint).
 * Indices 0..12 match each family creature's `defaultPad` in `roster.json`.
 * Zero front/back stage pairs share a column within |dx| < 75 & |dy| < 160 so
 * every monster's face remains completely visible when the whole family sings!
 */
export const PLACEMENT_PADS: PlacementPad[] = [
  // Mid row (5 stage pads — center hero Nico flanked by Dad & Frida)
  { index: 0, x: 800, y: 544, row: 'mid', isStage: true }, // Nico
  { index: 1, x: 612, y: 514, row: 'mid', isStage: true }, // Cassiano
  { index: 2, x: 988, y: 514, row: 'mid', isStage: true }, // Frida
  { index: 4, x: 1188, y: 502, row: 'mid', isStage: true }, // Hermes
  { index: 8, x: 412, y: 502, row: 'mid', isStage: true }, // Henrique

  // Front row (4 stage pads — staggered squarely between mid-row columns)
  { index: 3, x: 512, y: 622, row: 'front', isStage: true }, // Isabella
  { index: 5, x: 706, y: 638, row: 'front', isStage: true }, // Lia
  { index: 6, x: 894, y: 638, row: 'front', isStage: true }, // Anselmo
  { index: 7, x: 1088, y: 622, row: 'front', isStage: true }, // Erica

  // Back choir row (4 stage pads — clear >=210px vertically behind front row)
  { index: 9, x: 1084, y: 410, row: 'back', isStage: true }, // Nicole
  { index: 10, x: 516, y: 410, row: 'back', isStage: true }, // Laura
  { index: 11, x: 894, y: 398, row: 'back', isStage: true }, // Helena
  { index: 12, x: 706, y: 398, row: 'back', isStage: true }, // Tita

  // Scenic outer decoration & obstacle pads (outside main stage sightlines)
  { index: 13, x: 300, y: 556, row: 'front', isStage: false },
  { index: 14, x: 1300, y: 556, row: 'front', isStage: false },
  { index: 15, x: 388, y: 638, row: 'front', isStage: false },
  { index: 16, x: 1212, y: 638, row: 'front', isStage: false },
  { index: 17, x: 588, y: 336, row: 'back', isStage: false },
  { index: 18, x: 1012, y: 336, row: 'back', isStage: false },
  { index: 19, x: 800, y: 682, row: 'front', isStage: false },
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
 * Bakery, Nursery, and all 13 monsters fit cleanly inside the open viewport
 * band between the top HUD strip and bottom dock.
 */
export function computeCameraFraming(viewW: number, viewH: number): CameraFraming {
  const safeW = Math.max(240, viewW);
  const safeH = Math.max(240, viewH);
  const isPortrait = safeH > safeW * 1.05;
  const isCompactLandscape = !isPortrait && safeH <= 460;

  // HUD reserved margins in screen pixels
  const topReserve = isPortrait ? 104 : isCompactLandscape ? 48 : 74;
  const bottomReserve = isPortrait ? 86 : isCompactLandscape ? 54 : 88;
  const availH = Math.max(180, safeH - topReserve - bottomReserve);
  const availW = safeW * (isPortrait ? 0.98 : isCompactLandscape ? 0.96 : 0.96);

  // Logical bounds covering widened island + castle crown + bakery + nursery
  const contentW = isPortrait ? 1320 : isCompactLandscape ? 1360 : 1380;
  const contentH = isPortrait ? 720 : isCompactLandscape ? 720 : 710;

  const zoomW = availW / contentW;
  const zoomH = availH / contentH;
  const baseZoom = Math.min(zoomW, zoomH);

  // Shift camera center so the island settles centered inside the open band
  const verticalBiasScreenPx = (bottomReserve - topReserve) * 0.5;
  const centerY = 472 + verticalBiasScreenPx / Math.max(0.22, baseZoom);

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
  if (zoom <= framing.baseZoom * 1.03) {
    return { x: framing.centerX, y: framing.centerY };
  }
  const panSlack = (zoom - framing.baseZoom) / framing.baseZoom;
  const maxOffsetX = Math.min(520, 380 * panSlack + 90);
  const maxOffsetY = Math.min(280, 220 * panSlack + 60);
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
    const dy = (pad.y - worldY) * 1.15;
    const d = Math.hypot(dx, dy);
    if (d < bestDist) {
      bestDist = d;
      best = pad;
    }
  }
  return best;
}
