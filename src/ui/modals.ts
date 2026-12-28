import type {
  ActiveModal,
  CreatureConfig,
  GameStateSnapshot,
  IGameController,
} from '../types';
import {
  ELEMENT_META,
  escapeHtml,
  formatCountdown,
  formatNumber,
  getCycleCoins,
  getDecorationBonusPercent,
  getEffectiveAudible,
  getFeedCost,
} from './helpers';
import { ICONS, renderResourceIcon, renderSmartImg, wireImageFallbacks } from './icons';

export interface ModalContext {
  controller: IGameController;
  snap: GameStateSnapshot;
  resetConfirmOpen: boolean;
  setResetConfirmOpen: (open: boolean) => void;
}

const CONFETTI_COLORS = ['#ff5d8f', '#ff9f1c', '#ffe156', '#2ec4b6', '#a855f7', '#4cc9f0', '#28b45c'];

export function computeModalStructureKey(
  modal: ActiveModal,
  snap: GameStateSnapshot,
  controller: IGameController,
  resetConfirmOpen: boolean
): string {
  if (!modal) return 'none';
  switch (modal) {
    case 'nursery': {
      const unlocked = [...snap.unlockedIds].sort().join(',');
      const stored = snap.creatures
        .filter((c) => c.stored)
        .map((c) => c.id)
        .sort()
        .join(',');
      const eggId = snap.nurseryEgg?.creatureId ?? 'none';
      const eggStarted = snap.nurseryEgg?.startedAt ?? 0;
      return `nursery|u:${unlocked}|s:${stored}|e:${eggId}:${eggStarted}`;
    }
    case 'hatch-reveal':
      return `reveal|${controller.getLastHatchedId() ?? 'none'}`;
    case 'bakery': {
      const orders = snap.bakeryOrders.map((o) => `${o.uid}:${o.recipeId}`).join(',');
      return `bakery|${orders}`;
    }
    case 'creature': {
      const id = snap.selectedCreatureId ?? 'none';
      const placed = snap.creatures.find((c) => c.id === id);
      return `creature|${id}|lv:${placed?.level ?? 0}|st:${placed?.stored ? 1 : 0}`;
    }
    case 'mixer': {
      const unlocked = [...snap.unlockedIds].sort().join(',');
      const stored = snap.creatures
        .filter((c) => c.stored)
        .map((c) => c.id)
        .sort()
        .join(',');
      return `mixer|u:${unlocked}|s:${stored}`;
    }
    case 'shop': {
      const stored = snap.creatures
        .filter((c) => c.stored)
        .map((c) => c.id)
        .sort()
        .join(',');
      const decCount = snap.decorations.length;
      return `shop|s:${stored}|d:${decCount}|r:${resetConfirmOpen ? 1 : 0}`;
    }
    default:
      return String(modal);
  }
}

export function getModalHeaderMeta(
  modal: ActiveModal,
  snap: GameStateSnapshot,
  controller: IGameController
): { title: string; subtitle: string; cardClass: string; backdropClass: string } {
  switch (modal) {
    case 'nursery':
      return {
        title: 'Egg Nursery',
        subtitle: `${snap.unlockedIds.length}/${controller.roster.creatures.length} family monsters unlocked`,
        cardClass: '',
        backdropClass: '',
      };
    case 'hatch-reveal':
      return {
        title: 'A New Singer Hatched!',
        subtitle: 'Welcome to the family band!',
        cardClass: 'is-reveal',
        backdropClass: '',
      };
    case 'bakery':
      return {
        title: 'Family Bakery',
        subtitle: 'Bake yummy treats to level up your singers',
        cardClass: 'is-compact',
        backdropClass: '',
      };
    case 'creature': {
      const cfg = controller.roster.creatures.find((c) => c.id === snap.selectedCreatureId);
      return {
        title: cfg ? `${cfg.name}` : 'Singer Info',
        subtitle: cfg ? `${cfg.monsterName} • ${cfg.relation}` : '',
        cardClass: 'is-creature',
        backdropClass: 'is-creature-mode',
      };
    }
    case 'mixer':
      return {
        title: 'Family Band Mixer',
        subtitle: `${snap.bpm} BPM • Solo or mute any voice live`,
        cardClass: '',
        backdropClass: '',
      };
    case 'shop':
      return {
        title: 'Island Shop',
        subtitle: 'Place creatures & cozy music decorations',
        cardClass: 'is-compact',
        backdropClass: '',
      };
    default:
      return { title: '', subtitle: '', cardClass: '', backdropClass: '' };
  }
}

function getOrderedCreatures(creatures: CreatureConfig[]): CreatureConfig[] {
  return [...creatures].sort((a, b) => a.unlockOrder - b.unlockOrder);
}

export function renderModalBody(bodyEl: HTMLElement, ctx: ModalContext): void {
  const { snap, controller } = ctx;
  const modal = snap.activeModal;
  if (!modal) {
    bodyEl.innerHTML = '';
    return;
  }

  switch (modal) {
    case 'nursery':
      bodyEl.innerHTML = buildNurseryHtml(ctx);
      break;
    case 'hatch-reveal':
      bodyEl.innerHTML = buildHatchRevealHtml(ctx);
      break;
    case 'bakery':
      bodyEl.innerHTML = buildBakeryHtml(ctx);
      break;
    case 'creature':
      bodyEl.innerHTML = buildCreatureHtml(ctx);
      break;
    case 'mixer':
      bodyEl.innerHTML = buildMixerHtml(ctx);
      break;
    case 'shop':
      bodyEl.innerHTML = buildShopHtml(ctx);
      break;
  }

  wireImageFallbacks(bodyEl);
  patchModalDynamicState(bodyEl, ctx, Date.now());
  void controller;
}

function buildNurseryHtml(ctx: ModalContext): string {
  const { snap, controller } = ctx;
  const unlockedSet = new Set(snap.unlockedIds);
  const placedMap = new Map(snap.creatures.map((c) => [c.id, c]));
  const egg = snap.nurseryEgg;
  const eggCfg = egg ? controller.roster.creatures.find((c) => c.id === egg.creatureId) : undefined;

  let bannerHtml = '';
  if (egg && eggCfg) {
    bannerHtml = `
      <div class="msn-incubate-banner" data-role="nursery-banner">
        ${renderSmartImg(eggCfg.eggSprite, `${eggCfg.name} egg`, 'msn-incubate-egg', eggCfg.accentColor, '🥚')}
        <div class="msn-incubate-info">
          <div class="msn-incubate-title">
            <span>Hatching: ${escapeHtml(eggCfg.name)} (${escapeHtml(eggCfg.monsterName)})</span>
            <span class="msn-timer-pill" data-role="egg-timer">--</span>
          </div>
          <div class="msn-progress">
            <div class="msn-progress-fill" data-role="egg-progress"></div>
          </div>
        </div>
        <button type="button" class="msn-btn msn-btn-gold msn-btn-sm msn-hidden" data-action="complete-hatch" data-role="egg-hatch-btn">
          Hatch Now!
        </button>
      </div>
    `;
  } else {
    bannerHtml = `
      <div class="msn-incubate-banner">
        <div class="msn-incubate-info">
          <div class="msn-incubate-title">
            <span>Nest Ready for an Egg!</span>
          </div>
          <div class="msn-card-relation">Pick any locked family member below — quick 5–22s hatch times!</div>
        </div>
      </div>
    `;
  }

  const cardsHtml = getOrderedCreatures(controller.roster.creatures)
    .map((cfg) => {
      const isUnlocked = unlockedSet.has(cfg.id);
      const placed = placedMap.get(cfg.id);
      const isIncubating = egg?.creatureId === cfg.id;
      const isFrida = cfg.id === 'frida';
      const elMeta = ELEMENT_META[cfg.element];

      const imgSrc = isUnlocked ? cfg.sprites.idle : cfg.eggSprite;
      const imgClass = isUnlocked ? 'msn-card-avatar' : 'msn-card-avatar is-locked-egg';

      let footerHtml = '';
      if (isUnlocked && placed?.stored) {
        footerHtml = `
          <button type="button" class="msn-btn msn-btn-teal msn-btn-sm" style="width:100%;" data-action="place-creature" data-creature-id="${escapeHtml(cfg.id)}">
            Place on Island
          </button>
        `;
      } else if (isUnlocked) {
        footerHtml = `
          <span class="msn-status-pill">
            ${ICONS.check} Singing • Lv.${placed?.level ?? 1}
          </span>
          <button type="button" class="msn-btn msn-btn-sm" data-action="inspect-creature" data-creature-id="${escapeHtml(cfg.id)}" aria-label="Inspect ${escapeHtml(cfg.name)}">
            Info
          </button>
        `;
      } else if (isIncubating) {
        footerHtml = `
          <span class="msn-status-pill is-incubating" data-role="card-incubating-${escapeHtml(cfg.id)}">
            Hatching…
          </span>
        `;
      } else {
        const disabledAttr = egg ? 'disabled' : '';
        footerHtml = `
          <button
            type="button"
            class="msn-btn msn-btn-gold msn-btn-sm"
            style="width:100%;"
            data-action="start-hatch"
            data-creature-id="${escapeHtml(cfg.id)}"
            data-cost="${cfg.unlockCost}"
            ${disabledAttr}
          >
            ${renderResourceIcon('coin')} ${formatNumber(cfg.unlockCost)} • Hatch (${cfg.hatchSeconds}s)
          </button>
        `;
      }

      return `
        <article class="msn-creature-card ${isFrida ? 'is-frida' : ''} ${isUnlocked ? 'is-unlocked' : ''}">
          <div class="msn-creature-top">
            ${renderSmartImg(imgSrc, cfg.name, imgClass, cfg.accentColor, isUnlocked ? cfg.name.slice(0, 2) : '🥚')}
            <div class="msn-card-meta">
              <div class="msn-card-name">${escapeHtml(cfg.name)}</div>
              <div class="msn-card-monster">${escapeHtml(cfg.monsterName)}</div>
              <div class="msn-card-relation">${escapeHtml(cfg.relation)}</div>
              <div class="msn-card-tags">
                <span class="msn-chip" style="background:${elMeta.bg};border-color:${elMeta.border};color:${elMeta.text};">
                  ${escapeHtml(elMeta.label)}
                </span>
                ${
                  isFrida
                    ? `<span class="msn-mascot-ribbon">${ICONS.paw} #13 Mascot</span>`
                    : ''
                }
              </div>
            </div>
          </div>
          <div class="msn-card-instrument">♪ ${escapeHtml(cfg.instrument)}</div>
          <div class="msn-card-footer">${footerHtml}</div>
        </article>
      `;
    })
    .join('');

  return `${bannerHtml}<div class="msn-nursery-grid">${cardsHtml}</div>`;
}

function buildHatchRevealHtml(ctx: ModalContext): string {
  const { controller } = ctx;
  const lastId = controller.getLastHatchedId();
  const cfg = controller.roster.creatures.find((c) => c.id === lastId) ?? controller.roster.creatures[0];
  const elMeta = ELEMENT_META[cfg.element];

  const confetti = Array.from({ length: 18 }, (_, i) => {
    const left = (i * 5.7 + (i % 3) * 2) % 96;
    const delay = ((i * 0.23) % 2.2).toFixed(2);
    const dur = (2.1 + (i % 4) * 0.28).toFixed(2);
    const color = CONFETTI_COLORS[i % CONFETTI_COLORS.length];
    return `<span class="msn-confetti-dot" style="left:${left}%;background:${color};animation-delay:${delay}s;animation-duration:${dur}s;"></span>`;
  }).join('');

  return `
    <div class="msn-reveal-body" style="display:flex;flex-direction:column;gap:10px;width:100%;">
      <div class="msn-confetti-layer" aria-hidden="true">${confetti}</div>
      <div class="msn-reveal-burst">
        ${renderSmartImg(cfg.sprites.sing, `${cfg.name} singing`, 'msn-reveal-sprite', cfg.accentColor, cfg.name.slice(0, 2))}
      </div>
      <h3 class="msn-reveal-monster">${escapeHtml(cfg.monsterName)}!</h3>
      <p class="msn-reveal-sub">
        ${escapeHtml(cfg.name)} • ${escapeHtml(cfg.relation)}
      </p>
      <div style="display:flex;gap:6px;justify-content:center;flex-wrap:wrap;z-index:1;">
        <span class="msn-chip" style="background:${elMeta.bg};border-color:${elMeta.border};color:${elMeta.text};">
          ${escapeHtml(elMeta.label)}
        </span>
        <span class="msn-chip" style="background:#fff4cc;border-color:#d9890b;color:#784200;">
          ♪ ${escapeHtml(cfg.instrument)}
        </span>
        ${
          cfg.id === 'frida'
            ? `<span class="msn-mascot-ribbon">${ICONS.paw} Family Dog Mascot #13!</span>`
            : ''
        }
      </div>
      <p class="msn-reveal-bio">${escapeHtml(cfg.bio)}</p>
      <button type="button" class="msn-btn msn-btn-gold" style="min-width:210px;min-height:54px;font-size:1.12rem;z-index:1;" data-action="close-modal">
        ${ICONS.musicNote} Let's Sing!
      </button>
    </div>
  `;
}

function buildBakeryHtml(ctx: ModalContext): string {
  const { snap, controller } = ctx;

  const recipesHtml = controller.roster.recipes
    .map((recipe) => {
      return `
        <div class="msn-recipe-card">
          ${renderSmartImg(recipe.icon, recipe.name, 'msn-recipe-icon', '#ffb86b', '🧁')}
          <div class="msn-recipe-name">${escapeHtml(recipe.name)}</div>
          <div class="msn-recipe-meta">${escapeHtml(recipe.subtitle)}</div>
          <div class="msn-recipe-meta">
            <strong>+${recipe.treats} treats</strong> • ${recipe.bakeSeconds}s • +${recipe.xp} XP
          </div>
          <button
            type="button"
            class="msn-btn msn-btn-teal msn-btn-sm"
            style="width:100%;"
            data-action="start-bake"
            data-recipe-id="${escapeHtml(recipe.id)}"
            data-cost="${recipe.cost}"
          >
            ${renderResourceIcon('coin')} ${formatNumber(recipe.cost)} • Bake
          </button>
        </div>
      `;
    })
    .join('');

  let ovenHtml = '';
  if (snap.bakeryOrders.length === 0) {
    ovenHtml = `<div class="msn-empty-note">The oven is warm and ready! Pick a yummy recipe above to bake treats.</div>`;
  } else {
    ovenHtml = snap.bakeryOrders
      .map((order) => {
        const recipe = controller.roster.recipes.find((r) => r.id === order.recipeId);
        const label = recipe ? recipe.name : 'Treats';
        const treatQty = recipe ? `+${recipe.treats}` : '';
        return `
          <div class="msn-oven-slot" data-role="oven-slot" data-order-uid="${escapeHtml(order.uid)}">
            ${renderSmartImg(recipe?.icon ?? 'assets/island/treat.png', label, 'msn-mixer-avatar', '#ffb86b', '🧁')}
            <div class="msn-incubate-info">
              <div class="msn-incubate-title">
                <span>${escapeHtml(label)} <small style="color:var(--ink-soft);">(${treatQty})</small></span>
                <span class="msn-timer-pill" data-role="oven-timer" data-order-uid="${escapeHtml(order.uid)}">--</span>
              </div>
              <div class="msn-progress">
                <div class="msn-progress-fill" data-role="oven-progress" data-order-uid="${escapeHtml(order.uid)}"></div>
              </div>
            </div>
            <button
              type="button"
              class="msn-btn msn-btn-mint msn-btn-sm msn-hidden"
              data-action="collect-bake"
              data-order-uid="${escapeHtml(order.uid)}"
              data-role="oven-collect-btn"
            >
              Collect Treat!
            </button>
          </div>
        `;
      })
      .join('');
  }

  return `
    <div class="msn-section-label">
      <span>Cozy Treat Recipes</span>
      <span>You have: <strong data-role="bakery-treats">${formatNumber(snap.treats)}</strong> treats</span>
    </div>
    <div class="msn-recipe-grid">${recipesHtml}</div>
    <div class="msn-section-label">
      <span>Warm Ovens (${snap.bakeryOrders.length})</span>
    </div>
    <div class="msn-oven-list">${ovenHtml}</div>
  `;
}

function buildCreatureHtml(ctx: ModalContext): string {
  const { snap, controller } = ctx;
  const id = snap.selectedCreatureId;
  const cfg = controller.roster.creatures.find((c) => c.id === id);
  const placed = snap.creatures.find((c) => c.id === id);
  if (!cfg || !placed) {
    return `<div class="msn-empty-note">Tap any singing family monster on the island to inspect them!</div>`;
  }

  const maxLv = controller.roster.maxCreatureLevel;
  const isMax = placed.level >= maxLv;
  const feedCost = getFeedCost(cfg, placed.level);
  const decBonus = getDecorationBonusPercent(
    snap,
    new Map(controller.roster.decorations.map((d) => [d.id, d.bonusPercent]))
  );
  const cycleCoins = getCycleCoins(cfg, placed, decBonus);
  const elMeta = ELEMENT_META[cfg.element];
  const lvPct = Math.min(100, Math.round((placed.level / maxLv) * 100));

  return `
    <div class="msn-inspector-body" style="display:flex;flex-direction:column;">
      <div class="msn-inspector-hero">
        ${renderSmartImg(cfg.sprites.sing, cfg.name, `msn-inspector-avatar ${placed.muted ? 'is-muted' : ''}`, cfg.accentColor, cfg.name.slice(0, 2))}
        <div class="msn-card-meta">
          <div class="msn-card-tags" style="margin-bottom:2px;">
            <span class="msn-chip" style="background:${elMeta.bg};border-color:${elMeta.border};color:${elMeta.text};">
              ${escapeHtml(elMeta.label)}
            </span>
            ${cfg.id === 'frida' ? `<span class="msn-mascot-ribbon">${ICONS.paw} #13</span>` : ''}
          </div>
          <div class="msn-card-instrument" style="margin-top:2px;">♪ ${escapeHtml(cfg.instrument)}</div>
        </div>
      </div>

      <div>
        <div style="display:flex;justify-content:space-between;font-family:var(--font-display);font-weight:700;font-size:0.84rem;margin-bottom:4px;">
          <span>Level ${placed.level} / ${maxLv}</span>
          <span>${isMax ? 'MAX STAR!' : `${Math.round(lvPct)}%`}</span>
        </div>
        <div class="msn-progress">
          <div class="msn-progress-fill ${isMax ? 'is-ready' : ''}" style="width:${lvPct}%;"></div>
        </div>
      </div>

      <div class="msn-inspector-stats">
        <div class="msn-stat-box">
          Coins / cycle
          <strong>${formatNumber(cycleCoins)} / ${cfg.coinIntervalSec}s</strong>
        </div>
        <div class="msn-stat-box">
          Waiting coins
          <strong data-role="inspector-pending">${formatNumber(placed.pendingCoins)}</strong>
        </div>
      </div>

      <button
        type="button"
        class="msn-btn msn-btn-gold"
        style="width:100%;"
        data-action="feed-creature"
        data-creature-id="${escapeHtml(cfg.id)}"
        data-feed-cost="${feedCost}"
        ${isMax ? 'disabled' : ''}
      >
        ${
          isMax
            ? `${ICONS.star} Max Level!`
            : `${renderResourceIcon('treat')} Feed Treat (${feedCost} • You: <span data-role="inspector-treats">${formatNumber(snap.treats)}</span>)`
        }
      </button>

      <div class="msn-inspector-actions">
        <button
          type="button"
          class="msn-btn msn-btn-sm ${placed.muted ? 'msn-btn-danger' : 'msn-btn-teal'}"
          data-action="toggle-mute"
          data-creature-id="${escapeHtml(cfg.id)}"
          data-role="inspector-mute-btn"
        >
          ${placed.muted ? 'Unmute' : 'Mute'}
        </button>
        <button
          type="button"
          class="msn-btn msn-btn-sm ${placed.solo ? 'msn-btn-gold' : ''}"
          data-action="toggle-solo"
          data-creature-id="${escapeHtml(cfg.id)}"
          data-role="inspector-solo-btn"
        >
          ${placed.solo ? 'Unsolo' : 'Solo'}
        </button>
      </div>

      <div class="msn-tip-line">Tip: Drag ${escapeHtml(cfg.name)} on the island to move their spot!</div>
    </div>
  `;
}

function buildMixerHtml(ctx: ModalContext): string {
  const { snap, controller } = ctx;
  const unlockedSet = new Set(snap.unlockedIds);

  const rowsHtml = getOrderedCreatures(controller.roster.creatures)
    .map((cfg) => {
      const isUnlocked = unlockedSet.has(cfg.id);
      const imgSrc = isUnlocked ? cfg.sprites.idle : cfg.eggSprite;
      return `
        <div
          class="msn-mixer-row ${isUnlocked ? '' : 'is-locked'}"
          data-role="mixer-row"
          data-creature-id="${escapeHtml(cfg.id)}"
        >
          ${renderSmartImg(imgSrc, cfg.name, 'msn-mixer-avatar', cfg.accentColor, isUnlocked ? cfg.name.slice(0, 2) : '🔒')}
          <div class="msn-mixer-info">
            <div class="msn-mixer-name">
              <span>${escapeHtml(cfg.name)}</span>
              ${cfg.id === 'frida' ? `<span class="msn-mascot-ribbon" style="padding:1px 6px;font-size:0.62rem;">#13</span>` : ''}
            </div>
            <div class="msn-mixer-role">${escapeHtml(cfg.instrument)}</div>
            <div class="msn-meter-track">
              <div class="msn-meter-fill" data-role="meter-fill" data-creature-id="${escapeHtml(cfg.id)}"></div>
            </div>
          </div>
          <div class="msn-mixer-btns">
            <button
              type="button"
              class="msn-sm-toggle"
              data-action="toggle-solo"
              data-role="mixer-solo-btn"
              data-creature-id="${escapeHtml(cfg.id)}"
              aria-label="Solo ${escapeHtml(cfg.name)}"
              title="Solo"
              ${isUnlocked ? '' : 'disabled'}
            >S</button>
            <button
              type="button"
              class="msn-sm-toggle"
              data-action="toggle-mute"
              data-role="mixer-mute-btn"
              data-creature-id="${escapeHtml(cfg.id)}"
              aria-label="Mute ${escapeHtml(cfg.name)}"
              title="Mute"
              ${isUnlocked ? '' : 'disabled'}
            >M</button>
          </div>
        </div>
      `;
    })
    .join('');

  return `
    <div class="msn-mixer-controls">
      <button type="button" class="msn-btn msn-btn-teal msn-btn-sm" data-action="unmute-all">
        ${ICONS.unmuteAll} Unmute All
      </button>
      <button type="button" class="msn-btn msn-btn-berry msn-btn-sm" data-action="surprise-jam">
        ${ICONS.bolt} Surprise Jam!
      </button>
      <button
        type="button"
        class="msn-btn msn-btn-coral msn-btn-sm"
        data-action="toggle-party"
        data-role="mixer-party-btn"
      >
        ${ICONS.sparkle} Dance Party: ${snap.danceParty ? 'ON' : 'OFF'}
      </button>
    </div>
    <div class="msn-mixer-list">${rowsHtml}</div>
  `;
}

function buildShopHtml(ctx: ModalContext): string {
  const { snap, controller, resetConfirmOpen } = ctx;
  const storedCreatures = snap.creatures.filter((c) => c.stored);

  let storedHtml = '';
  if (storedCreatures.length > 0) {
    const storedCards = storedCreatures
      .map((sc) => {
        const cfg = controller.roster.creatures.find((c) => c.id === sc.id);
        if (!cfg) return '';
        return `
          <div class="msn-shop-card" style="background:linear-gradient(180deg,#fff9e6 0%,#ffeab0 100%);">
            <div class="msn-shop-card-head">
              ${renderSmartImg(cfg.sprites.idle, cfg.name, 'msn-shop-sprite', cfg.accentColor, cfg.name.slice(0, 2))}
              <div class="msn-card-meta">
                <div class="msn-card-name">${escapeHtml(cfg.name)}</div>
                <div class="msn-card-relation">${escapeHtml(cfg.monsterName)} • Lv.${sc.level}</div>
              </div>
            </div>
            <button type="button" class="msn-btn msn-btn-teal msn-btn-sm" data-action="place-creature" data-creature-id="${escapeHtml(cfg.id)}">
              Place on Island
            </button>
          </div>
        `;
      })
      .join('');
    storedHtml = `
      <div class="msn-section-label"><span>Ready to Place</span></div>
      <div class="msn-shop-grid">${storedCards}</div>
    `;
  }

  const decOwned = new Map<string, number>();
  for (const d of snap.decorations) {
    decOwned.set(d.decorationId, (decOwned.get(d.decorationId) ?? 0) + 1);
  }

  const decCards = controller.roster.decorations
    .map((dec) => {
      const owned = decOwned.get(dec.id) ?? 0;
      return `
        <div class="msn-shop-card">
          <div class="msn-shop-card-head">
            ${renderSmartImg(dec.sprite, dec.name, 'msn-shop-sprite', '#a7f3d0', '🌼')}
            <div class="msn-card-meta">
              <div class="msn-card-name">${escapeHtml(dec.name)}</div>
              <div class="msn-card-tags">
                <span class="msn-bonus-badge">+${dec.bonusPercent}% coins</span>
                ${owned > 0 ? `<span class="msn-card-relation">Owned: ${owned}</span>` : ''}
              </div>
            </div>
          </div>
          <div class="msn-card-relation">${escapeHtml(dec.description)}</div>
          <button
            type="button"
            class="msn-btn msn-btn-gold msn-btn-sm"
            data-action="buy-decoration"
            data-decoration-id="${escapeHtml(dec.id)}"
            data-cost="${dec.cost}"
          >
            ${renderResourceIcon('coin')} ${formatNumber(dec.cost)} • Buy
          </button>
        </div>
      `;
    })
    .join('');

  const resetHtml = resetConfirmOpen
    ? `
      <div class="msn-reset-row">
        <span style="font-size:0.8rem;font-weight:800;color:#991b1b;">Erase island progress & start fresh?</span>
        <div style="display:flex;gap:6px;">
          <button type="button" class="msn-btn msn-btn-danger msn-btn-sm" data-action="reset-confirm">Yes, Reset</button>
          <button type="button" class="msn-btn msn-btn-sm" data-action="reset-cancel">Cancel</button>
        </div>
      </div>
    `
    : `
      <div class="msn-reset-row">
        <span style="font-size:0.78rem;font-weight:700;color:var(--ink-soft);">Progress saves automatically in your browser.</span>
        <button type="button" class="msn-btn msn-btn-sm" data-action="reset-prompt">Reset Save</button>
      </div>
    `;

  return `
    ${storedHtml}
    <div class="msn-tip-line">
      Tip: Tap mossy rocks & snappy bushes on the island to clear them for bonus XP!
    </div>
    <div class="msn-section-label"><span>Island Decorations</span></div>
    <div class="msn-shop-grid">${decCards}</div>
    ${resetHtml}
  `;
}

/**
 * Lightweight in-place patcher that updates timers, progress bars, coin/treat affordability,
 * and Mute/Solo toggle states WITHOUT rebuilding DOM nodes (zero flicker or lost taps!).
 */
export function patchModalDynamicState(
  bodyEl: HTMLElement,
  ctx: ModalContext,
  nowMs: number
): void {
  const { snap, controller } = ctx;
  const modal = snap.activeModal;
  if (!modal) return;

  if (modal === 'nursery') {
    const egg = snap.nurseryEgg;
    if (egg) {
      const remaining = Math.max(0, egg.readyAt - nowMs);
      const totalMs = Math.max(1000, egg.durationSec * 1000);
      const pct = Math.min(100, Math.max(0, ((totalMs - remaining) / totalMs) * 100));
      const isReady = remaining <= 0;

      const banner = bodyEl.querySelector<HTMLElement>('[data-role="nursery-banner"]');
      const timer = bodyEl.querySelector<HTMLElement>('[data-role="egg-timer"]');
      const bar = bodyEl.querySelector<HTMLElement>('[data-role="egg-progress"]');
      const hatchBtn = bodyEl.querySelector<HTMLElement>('[data-role="egg-hatch-btn"]');
      const cardStatus = bodyEl.querySelector<HTMLElement>(
        `[data-role="card-incubating-${egg.creatureId}"]`
      );

      if (banner) banner.classList.toggle('is-ready', isReady);
      if (timer) {
        timer.textContent = isReady ? 'READY!' : formatCountdown(remaining);
        timer.classList.toggle('is-ready', isReady);
      }
      if (bar) {
        bar.style.width = `${pct.toFixed(1)}%`;
        bar.classList.toggle('is-ready', isReady);
      }
      if (hatchBtn) hatchBtn.classList.toggle('msn-hidden', !isReady);
      if (cardStatus) cardStatus.textContent = isReady ? 'Ready to Hatch!' : formatCountdown(remaining);
    }

    bodyEl.querySelectorAll<HTMLButtonElement>('[data-action="start-hatch"]').forEach((btn) => {
      const cost = Number(btn.dataset.cost ?? 0);
      btn.disabled = Boolean(egg) || snap.coins < cost;
    });
    return;
  }

  if (modal === 'bakery') {
    const treatsEl = bodyEl.querySelector<HTMLElement>('[data-role="bakery-treats"]');
    if (treatsEl) treatsEl.textContent = formatNumber(snap.treats);

    bodyEl.querySelectorAll<HTMLButtonElement>('[data-action="start-bake"]').forEach((btn) => {
      const cost = Number(btn.dataset.cost ?? 0);
      btn.disabled = snap.coins < cost;
    });

    for (const order of snap.bakeryOrders) {
      const remaining = Math.max(0, order.readyAt - nowMs);
      const totalMs = Math.max(1000, order.durationSec * 1000);
      const pct = Math.min(100, Math.max(0, ((totalMs - remaining) / totalMs) * 100));
      const isReady = remaining <= 0;

      const slot = bodyEl.querySelector<HTMLElement>(
        `[data-role="oven-slot"][data-order-uid="${order.uid}"]`
      );
      const timer = bodyEl.querySelector<HTMLElement>(
        `[data-role="oven-timer"][data-order-uid="${order.uid}"]`
      );
      const bar = bodyEl.querySelector<HTMLElement>(
        `[data-role="oven-progress"][data-order-uid="${order.uid}"]`
      );
      const btn = bodyEl.querySelector<HTMLElement>(
        `[data-action="collect-bake"][data-order-uid="${order.uid}"]`
      );

      if (slot) slot.classList.toggle('is-ready', isReady);
      if (timer) {
        timer.textContent = isReady ? 'READY!' : formatCountdown(remaining);
        timer.classList.toggle('is-ready', isReady);
      }
      if (bar) {
        bar.style.width = `${pct.toFixed(1)}%`;
        bar.classList.toggle('is-ready', isReady);
      }
      if (btn) btn.classList.toggle('msn-hidden', !isReady);
    }
    return;
  }

  if (modal === 'creature') {
    const id = snap.selectedCreatureId;
    const placed = snap.creatures.find((c) => c.id === id);
    if (!placed) return;

    const pendingEl = bodyEl.querySelector<HTMLElement>('[data-role="inspector-pending"]');
    if (pendingEl) pendingEl.textContent = formatNumber(placed.pendingCoins);

    const treatsEl = bodyEl.querySelector<HTMLElement>('[data-role="inspector-treats"]');
    if (treatsEl) treatsEl.textContent = formatNumber(snap.treats);

    const feedBtn = bodyEl.querySelector<HTMLButtonElement>('[data-action="feed-creature"]');
    if (feedBtn) {
      const isMax = placed.level >= controller.roster.maxCreatureLevel;
      const cost = Number(feedBtn.dataset.feedCost ?? 0);
      feedBtn.disabled = isMax || snap.treats < cost;
    }

    const avatar = bodyEl.querySelector<HTMLElement>('.msn-inspector-avatar');
    if (avatar) avatar.classList.toggle('is-muted', placed.muted);

    const muteBtn = bodyEl.querySelector<HTMLButtonElement>('[data-role="inspector-mute-btn"]');
    if (muteBtn) {
      muteBtn.textContent = placed.muted ? 'Unmute' : 'Mute';
      muteBtn.classList.toggle('msn-btn-danger', placed.muted);
      muteBtn.classList.toggle('msn-btn-teal', !placed.muted);
    }

    const soloBtn = bodyEl.querySelector<HTMLButtonElement>('[data-role="inspector-solo-btn"]');
    if (soloBtn) {
      soloBtn.textContent = placed.solo ? 'Unsolo' : 'Solo';
      soloBtn.classList.toggle('msn-btn-gold', placed.solo);
    }
    return;
  }

  if (modal === 'mixer') {
    const placedMap = new Map(snap.creatures.map((c) => [c.id, c]));
    bodyEl.querySelectorAll<HTMLElement>('[data-role="mixer-row"]').forEach((row) => {
      const id = row.dataset.creatureId ?? '';
      const placed = placedMap.get(id);
      if (!placed) return;
      const audible = getEffectiveAudible(placed, snap.creatures);
      row.classList.toggle('is-muted', !audible);
    });

    bodyEl.querySelectorAll<HTMLButtonElement>('[data-role="mixer-mute-btn"]').forEach((btn) => {
      const id = btn.dataset.creatureId ?? '';
      const placed = placedMap.get(id);
      btn.classList.toggle('is-mute-active', Boolean(placed?.muted));
    });

    bodyEl.querySelectorAll<HTMLButtonElement>('[data-role="mixer-solo-btn"]').forEach((btn) => {
      const id = btn.dataset.creatureId ?? '';
      const placed = placedMap.get(id);
      btn.classList.toggle('is-solo-active', Boolean(placed?.solo));
    });

    const partyBtn = bodyEl.querySelector<HTMLButtonElement>('[data-role="mixer-party-btn"]');
    if (partyBtn) {
      partyBtn.innerHTML = `${ICONS.sparkle} Dance Party: ${snap.danceParty ? 'ON' : 'OFF'}`;
    }
    return;
  }

  if (modal === 'shop') {
    bodyEl.querySelectorAll<HTMLButtonElement>('[data-action="buy-decoration"]').forEach((btn) => {
      const cost = Number(btn.dataset.cost ?? 0);
      btn.disabled = snap.coins < cost;
    });
  }
}
