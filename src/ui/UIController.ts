import type { ActiveModal, GameStateSnapshot, IGameController, ISoundEngine } from '../types';
import { formatNumber, getEffectiveAudible } from './helpers';
import { ICONS, renderResourceIcon, renderSmartImg, wireImageFallbacks } from './icons';
import {
  computeModalStructureKey,
  getModalHeaderMeta,
  patchModalDynamicState,
  renderModalBody,
} from './modals';
import './styles.css';

export function createUI(
  root: HTMLElement,
  controller: IGameController,
  soundEngine: ISoundEngine
): () => void {
  const shell = document.createElement('div');
  shell.className = 'msn-ui';
  shell.innerHTML = `
    <!-- 1. Splash Overlay ("Tap to Wake the Island!") -->
    <div class="msn-splash" data-role="splash">
      <div class="msn-splash-card">
        <span class="msn-splash-ribbon">${ICONS.musicNote} Family Musical Island</span>
        <h1 class="msn-splash-title">My Singing Nico</h1>
        <div class="msn-splash-cast">
          <span class="msn-splash-note-float is-n1" aria-hidden="true">♪</span>
          <span class="msn-splash-note-float is-n2" aria-hidden="true">♫</span>
          <span class="msn-splash-note-float is-n3" aria-hidden="true">♪</span>
          ${renderSmartImg('assets/sprites/nicolas_idle.png', 'Nico', 'msn-splash-hero', '#ff9f1c', 'Nico')}
          ${renderSmartImg('assets/sprites/frida_idle.png', 'Frida', 'msn-splash-hero is-frida', '#ff5d8f', 'Frida')}
        </div>
        <p class="msn-splash-subtitle">13 Family Monsters • One Joyful Song!</p>
        <button type="button" class="msn-btn msn-btn-gold msn-wake-btn" data-action="wake-island">
          ${ICONS.musicNote} Tap to Wake the Island!
        </button>
        <p class="msn-splash-note">Tap to unlock joyful music • Kid-safe • Offline friendly</p>
      </div>
    </div>

    <!-- 2. Always-On Top HUD -->
    <header class="msn-hud-top msn-hidden" data-role="hud-top">
      <div class="msn-hud-group is-row-1">
        <div class="msn-pill" aria-label="Coins">
          ${renderResourceIcon('coin')}
          <span class="msn-pill-value" data-role="hud-coins">0</span>
        </div>
        <div class="msn-pill" aria-label="Treats">
          ${renderResourceIcon('treat')}
          <span class="msn-pill-value" data-role="hud-treats">0</span>
        </div>
        <button
          type="button"
          class="msn-btn msn-btn-icon msn-mute-btn"
          data-action="toggle-master-mute"
          data-role="hud-mute-btn"
          aria-label="Toggle master sound"
          title="Master Mute"
        >
          ${ICONS.soundOn}
        </button>
      </div>
      <div class="msn-hud-group is-row-2">
        <div class="msn-pill msn-level-pill" aria-label="Island Level">
          <span class="msn-level-badge" data-role="hud-level">1</span>
          <div class="msn-xp-wrap">
            <span class="msn-xp-label" data-role="hud-xp-label">XP 0/100</span>
            <div class="msn-xp-track">
              <div class="msn-xp-fill" data-role="hud-xp-fill"></div>
            </div>
          </div>
        </div>
        <div class="msn-pill msn-singing-pill" aria-label="Singing creatures count">
          ${ICONS.musicNote}
          <span class="msn-pill-value" data-role="hud-singing">1/13</span>
        </div>
        <button
          type="button"
          class="msn-btn msn-btn-gold msn-btn-sm msn-collect-pill"
          data-action="collect-all"
          data-role="hud-collect-btn"
          aria-label="Collect all waiting coins"
        >
          ${renderResourceIcon('coin')}
          <span data-role="hud-collect-label">Collect</span>
        </button>
      </div>
    </header>

    <!-- 3. Non-Blocking Toast Pill -->
    <div class="msn-toast msn-hidden" data-role="toast" role="status" aria-live="polite"></div>

    <!-- 4. Always-On Bottom Dock -->
    <nav class="msn-dock-wrap msn-hidden" data-role="hud-dock" aria-label="Island controls">
      <div class="msn-dock">
        <button type="button" class="msn-dock-btn" data-action="open-modal" data-modal="nursery" data-role="dock-nursery">
          <span class="msn-dock-icon">${ICONS.egg}</span>
          <span class="msn-dock-label">Nursery</span>
          <span class="msn-badge msn-hidden" data-role="badge-nursery">!</span>
        </button>
        <button type="button" class="msn-dock-btn" data-action="open-modal" data-modal="bakery" data-role="dock-bakery">
          <span class="msn-dock-icon">${ICONS.bakery}</span>
          <span class="msn-dock-label">Bakery</span>
          <span class="msn-badge msn-hidden" data-role="badge-bakery">0</span>
        </button>
        <button type="button" class="msn-dock-btn" data-action="open-modal" data-modal="mixer" data-role="dock-mixer">
          <span class="msn-dock-icon">${ICONS.mixer}</span>
          <span class="msn-dock-label">Mixer</span>
        </button>
        <button type="button" class="msn-dock-btn" data-action="open-modal" data-modal="shop" data-role="dock-shop">
          <span class="msn-dock-icon">${ICONS.shop}</span>
          <span class="msn-dock-label">Shop</span>
          <span class="msn-badge is-gold msn-hidden" data-role="badge-shop">0</span>
        </button>
        <button type="button" class="msn-dock-btn is-party" data-action="toggle-party" data-role="dock-party">
          <span class="msn-dock-icon">${ICONS.party}</span>
          <span class="msn-dock-label">Party!</span>
        </button>
      </div>
    </nav>

    <!-- 5. Modal Shell -->
    <div class="msn-modal-backdrop msn-hidden" data-role="modal-backdrop">
      <section class="msn-modal-card" data-role="modal-card" role="dialog" aria-modal="true">
        <div class="msn-modal-header">
          <div class="msn-modal-title-wrap">
            <div>
              <h2 class="msn-modal-title" data-role="modal-title"></h2>
              <p class="msn-modal-sub" data-role="modal-subtitle"></p>
            </div>
          </div>
          <button type="button" class="msn-btn msn-btn-icon msn-close-btn" data-action="close-modal" aria-label="Close modal">
            ${ICONS.close}
          </button>
        </div>
        <div class="msn-modal-body" data-role="modal-body"></div>
      </section>
    </div>
  `;

  root.innerHTML = '';
  root.appendChild(shell);
  wireImageFallbacks(shell);

  // Cached element references
  const q = <T extends HTMLElement>(role: string): T =>
    shell.querySelector<T>(`[data-role="${role}"]`)!;

  const splashEl = q<HTMLElement>('splash');
  const hudTopEl = q<HTMLElement>('hud-top');
  const hudDockEl = q<HTMLElement>('hud-dock');
  const hudCoinsEl = q<HTMLElement>('hud-coins');
  const hudTreatsEl = q<HTMLElement>('hud-treats');
  const hudLevelEl = q<HTMLElement>('hud-level');
  const hudXpLabelEl = q<HTMLElement>('hud-xp-label');
  const hudXpFillEl = q<HTMLElement>('hud-xp-fill');
  const hudSingingEl = q<HTMLElement>('hud-singing');
  const hudMuteBtn = q<HTMLButtonElement>('hud-mute-btn');
  const hudCollectBtn = q<HTMLButtonElement>('hud-collect-btn');
  const hudCollectLabel = q<HTMLElement>('hud-collect-label');
  const toastEl = q<HTMLElement>('toast');

  const dockNurseryBtn = q<HTMLButtonElement>('dock-nursery');
  const dockBakeryBtn = q<HTMLButtonElement>('dock-bakery');
  const dockMixerBtn = q<HTMLButtonElement>('dock-mixer');
  const dockShopBtn = q<HTMLButtonElement>('dock-shop');
  const dockPartyBtn = q<HTMLButtonElement>('dock-party');
  const badgeNurseryEl = q<HTMLElement>('badge-nursery');
  const badgeBakeryEl = q<HTMLElement>('badge-bakery');
  const badgeShopEl = q<HTMLElement>('badge-shop');

  const modalBackdropEl = q<HTMLElement>('modal-backdrop');
  const modalCardEl = q<HTMLElement>('modal-card');
  const modalTitleEl = q<HTMLElement>('modal-title');
  const modalSubtitleEl = q<HTMLElement>('modal-subtitle');
  const modalBodyEl = q<HTMLElement>('modal-body');

  let currentSnap: GameStateSnapshot = controller.getSnapshot();
  let lastModalKey = 'none';
  let lastToastId = -1;
  let toastTimeoutId: number | null = null;
  let resetConfirmOpen = false;
  let lastMasterMuted: boolean | null = null;
  let rafId = 0;
  let disposed = false;
  let wakeInFlight = false;
  let lastBadgeCheckMs = 0;

  const updateBadges = (snap: GameStateSnapshot, nowMs: number) => {
    const eggReady = Boolean(snap.nurseryEgg && snap.nurseryEgg.readyAt <= nowMs);
    badgeNurseryEl.classList.toggle('msn-hidden', !eggReady);
    badgeNurseryEl.textContent = '!';

    const readyBakes = snap.bakeryOrders.filter((o) => o.readyAt <= nowMs).length;
    badgeBakeryEl.classList.toggle('msn-hidden', readyBakes === 0);
    badgeBakeryEl.textContent = String(readyBakes);

    const storedCount = snap.creatures.filter((c) => c.stored).length;
    badgeShopEl.classList.toggle('msn-hidden', storedCount === 0);
    badgeShopEl.textContent = String(storedCount);
  };

  const renderFromSnapshot = (snap: GameStateSnapshot) => {
    currentSnap = snap;
    const nowMs = Date.now();
    const awake = snap.audioUnlocked;

    splashEl.classList.toggle('msn-hidden', awake);
    hudTopEl.classList.toggle('msn-hidden', !awake);
    hudDockEl.classList.toggle('msn-hidden', !awake);

    // Top HUD values
    hudCoinsEl.textContent = formatNumber(snap.coins);
    hudTreatsEl.textContent = formatNumber(snap.treats);
    hudLevelEl.textContent = String(snap.level);

    const xpNext = Math.max(1, snap.xpForNextLevel);
    const xpPct = Math.min(100, Math.round((snap.xp / xpNext) * 100));
    hudXpLabelEl.textContent = `XP ${formatNumber(snap.xp)}/${formatNumber(xpNext)}`;
    hudXpFillEl.style.width = `${xpPct}%`;

    const totalRoster = controller.roster.creatures.length;
    hudSingingEl.textContent = `${snap.singingCount}/${totalRoster}`;

    const pending = Math.floor(snap.totalPendingCoins);
    hudCollectBtn.disabled = pending <= 0;
    hudCollectBtn.classList.toggle('has-coins', pending > 0);
    hudCollectLabel.textContent = pending > 0 ? `+${formatNumber(pending)}` : 'Collect';

    if (lastMasterMuted !== snap.masterMuted) {
      lastMasterMuted = snap.masterMuted;
      hudMuteBtn.innerHTML = snap.masterMuted ? ICONS.soundOff : ICONS.soundOn;
      hudMuteBtn.setAttribute(
        'aria-label',
        snap.masterMuted ? 'Unmute master sound' : 'Mute master sound'
      );
    }

    // Dock active highlights
    dockNurseryBtn.classList.toggle('is-open', snap.activeModal === 'nursery');
    dockBakeryBtn.classList.toggle('is-open', snap.activeModal === 'bakery');
    dockMixerBtn.classList.toggle('is-open', snap.activeModal === 'mixer');
    dockShopBtn.classList.toggle('is-open', snap.activeModal === 'shop');
    dockPartyBtn.classList.toggle('is-active', snap.danceParty);

    updateBadges(snap, nowMs);

    // Toast notification
    if (snap.toast) {
      if (snap.toast.id !== lastToastId) {
        lastToastId = snap.toast.id;
        toastEl.textContent = snap.toast.message;
        toastEl.className = `msn-toast kind-${snap.toast.kind}`;
        if (toastTimeoutId !== null) window.clearTimeout(toastTimeoutId);
        toastTimeoutId = window.setTimeout(() => {
          controller.dismissToast();
        }, 3200);
      }
    } else {
      lastToastId = -1;
      toastEl.classList.add('msn-hidden');
    }

    // Modal handling (keyed so open modals don't flicker on coin ticks!)
    const modal = awake ? snap.activeModal : null;
    if (modal !== 'shop' && resetConfirmOpen) {
      resetConfirmOpen = false;
    }

    if (!modal) {
      modalBackdropEl.classList.add('msn-hidden');
      if (lastModalKey !== 'none') {
        lastModalKey = 'none';
        modalBodyEl.innerHTML = '';
      }
      return;
    }

    const header = getModalHeaderMeta(modal, snap, controller);
    modalBackdropEl.className = `msn-modal-backdrop ${header.backdropClass}`.trim();
    modalCardEl.className = `msn-modal-card ${header.cardClass}`.trim();
    modalTitleEl.textContent = header.title;
    modalSubtitleEl.textContent = header.subtitle;
    modalSubtitleEl.classList.toggle('msn-hidden', !header.subtitle);

    const ctx = {
      controller,
      snap,
      resetConfirmOpen,
      setResetConfirmOpen: (open: boolean) => {
        resetConfirmOpen = open;
        lastModalKey = '';
        renderFromSnapshot(controller.getSnapshot());
      },
    };

    const nextKey = computeModalStructureKey(modal, snap, controller, resetConfirmOpen);
    if (nextKey !== lastModalKey) {
      const prevScroll = modalBodyEl.scrollTop;
      const sameModalType = lastModalKey.startsWith(`${modal}|`);
      lastModalKey = nextKey;
      renderModalBody(modalBodyEl, ctx);
      if (sameModalType) {
        modalBodyEl.scrollTop = prevScroll;
      } else {
        modalBodyEl.scrollTop = 0;
      }
    } else {
      patchModalDynamicState(modalBodyEl, ctx, nowMs);
    }
  };

  // Smooth rAF loop for countdown timers, ready badges, and live Band Mixer beat meters
  const smoothedEnergy = new Map<string, number>();

  const tickFrame = (ts: number) => {
    if (disposed) return;
    rafId = window.requestAnimationFrame(tickFrame);

    const snap = currentSnap;
    if (!snap.audioUnlocked) return;

    const nowMs = Date.now();
    // Refresh badges ~4x/sec so Nursery/Bakery ready indicators pop immediately
    if (ts - lastBadgeCheckMs > 240) {
      lastBadgeCheckMs = ts;
      updateBadges(snap, nowMs);
      if (snap.activeModal === 'nursery' || snap.activeModal === 'bakery') {
        patchModalDynamicState(
          modalBodyEl,
          {
            controller,
            snap,
            resetConfirmOpen,
            setResetConfirmOpen: () => {},
          },
          nowMs
        );
      }
    }

    // Live 60fps beat energy meters inside Band Mixer
    if (snap.activeModal === 'mixer') {
      const placedMap = new Map(snap.creatures.map((c) => [c.id, c]));
      modalBodyEl.querySelectorAll<HTMLElement>('[data-role="meter-fill"]').forEach((bar) => {
        const id = bar.dataset.creatureId ?? '';
        const placed = placedMap.get(id);
        const audible = placed ? getEffectiveAudible(placed, snap.creatures) : false;
        const target =
          audible && !snap.masterMuted
            ? Math.max(0, Math.min(1, soundEngine.getVoiceEnergy(id)))
            : 0;
        const prev = smoothedEnergy.get(id) ?? 0;
        const next = target > prev ? prev + (target - prev) * 0.45 : prev * 0.86;
        smoothedEnergy.set(id, next);
        bar.style.width = `${(next * 100).toFixed(1)}%`;
      });
    }
  };

  // Delegated click handler (rock-solid even when modal content updates!)
  const handleClick = (ev: MouseEvent) => {
    const target = ev.target as HTMLElement | null;
    if (!target) return;

    // Dismiss toast on tap
    if (target.closest('[data-role="toast"]')) {
      controller.dismissToast();
      return;
    }

    // Backdrop click closes modal (except creature floating mode where pointer-events is none)
    if (target === modalBackdropEl && currentSnap.activeModal && currentSnap.activeModal !== 'creature') {
      controller.closeModal();
      return;
    }

    const btn = target.closest<HTMLElement>('[data-action]');
    if (!btn || (btn as HTMLButtonElement).disabled) return;
    const action = btn.dataset.action;

    switch (action) {
      case 'wake-island': {
        if (wakeInFlight) return;
        wakeInFlight = true;
        btn.setAttribute('aria-busy', 'true');
        controller
          .wakeIsland()
          .catch((err) => {
            console.warn('wakeIsland error:', err);
          })
          .finally(() => {
            wakeInFlight = false;
            btn.removeAttribute('aria-busy');
          });
        break;
      }
      case 'toggle-master-mute':
        controller.toggleMasterMute();
        break;
      case 'collect-all':
        controller.collectAllCoins();
        break;
      case 'open-modal': {
        const modal = (btn.dataset.modal || null) as ActiveModal;
        if (currentSnap.activeModal === modal) {
          controller.closeModal();
        } else {
          controller.openModal(modal);
        }
        break;
      }
      case 'close-modal':
        controller.closeModal();
        break;
      case 'toggle-party':
        controller.toggleDanceParty();
        break;
      case 'start-hatch': {
        const creatureId = btn.dataset.creatureId;
        if (creatureId) controller.startHatch(creatureId);
        break;
      }
      case 'complete-hatch':
        controller.completeHatch();
        break;
      case 'place-creature': {
        const creatureId = btn.dataset.creatureId;
        if (creatureId) controller.placeStoredCreature(creatureId);
        break;
      }
      case 'inspect-creature': {
        const creatureId = btn.dataset.creatureId;
        if (creatureId) controller.openModal('creature', creatureId);
        break;
      }
      case 'start-bake': {
        const recipeId = btn.dataset.recipeId;
        if (recipeId) controller.startBake(recipeId);
        break;
      }
      case 'collect-bake': {
        const uid = btn.dataset.orderUid;
        if (uid) controller.collectBake(uid);
        break;
      }
      case 'feed-creature': {
        const creatureId = btn.dataset.creatureId;
        if (creatureId) controller.feedCreature(creatureId);
        break;
      }
      case 'toggle-mute': {
        const creatureId = btn.dataset.creatureId;
        if (creatureId) controller.toggleMuteCreature(creatureId);
        break;
      }
      case 'toggle-solo': {
        const creatureId = btn.dataset.creatureId;
        if (creatureId) controller.toggleSoloCreature(creatureId);
        break;
      }
      case 'unmute-all':
        controller.unmuteAll();
        break;
      case 'surprise-jam':
        controller.triggerSurpriseJam();
        break;
      case 'buy-decoration': {
        const decId = btn.dataset.decorationId;
        if (decId) controller.buyDecoration(decId);
        break;
      }
      case 'reset-prompt':
        resetConfirmOpen = true;
        lastModalKey = '';
        renderFromSnapshot(controller.getSnapshot());
        break;
      case 'reset-cancel':
        resetConfirmOpen = false;
        lastModalKey = '';
        renderFromSnapshot(controller.getSnapshot());
        break;
      case 'reset-confirm':
        resetConfirmOpen = false;
        controller.resetProgress();
        controller.closeModal();
        break;
    }
  };

  const handleKeyDown = (ev: KeyboardEvent) => {
    if (ev.key === 'Escape' && currentSnap.activeModal) {
      controller.closeModal();
    }
  };

  // Prevent pointer/mouse/touch/wheel events on interactive UI overlays from reaching
  // Phaser 4's window-level MouseManager (fixes modal-to-canvas click-through!) while
  // preserving native scrolling and delegated UI clicks.
  const BLOCKED_CANVAS_EVENTS = [
    'pointerdown',
    'mousedown',
    'touchstart',
    'pointerup',
    'mouseup',
    'touchend',
    'wheel',
  ] as const;
  const UI_BLOCK_SELECTOR =
    '.msn-modal-backdrop, .msn-modal-card, .msn-hud-top .msn-pill, .msn-hud-top .msn-btn, .msn-dock, .msn-splash, .msn-toast, .msn-btn, .msn-dock-btn, .msn-sm-toggle';

  const stopCanvasLeak = (ev: Event) => {
    const target = ev.target as HTMLElement | null;
    if (!target) return;
    if (target.closest(UI_BLOCK_SELECTOR)) {
      ev.stopPropagation();
    }
  };

  for (const evtName of BLOCKED_CANVAS_EVENTS) {
    shell.addEventListener(evtName, stopCanvasLeak, { passive: true });
  }

  shell.addEventListener('click', handleClick);
  window.addEventListener('keydown', handleKeyDown);

  const unsub = controller.subscribe(renderFromSnapshot);
  renderFromSnapshot(controller.getSnapshot());
  rafId = window.requestAnimationFrame(tickFrame);

  // Optional ?debug=1 read-only telemetry overlay for automated live-browser QA
  const debugEnabled = new URLSearchParams(window.location.search).get('debug') === '1';
  let debugEl: HTMLPreElement | null = null;
  let debugIntervalId: number | null = null;
  if (debugEnabled) {
    debugEl = document.createElement('pre');
    debugEl.id = 'msn-debug-telemetry';
    debugEl.className = 'msn-debug-telemetry';
    debugEl.setAttribute('aria-label', 'Debug Telemetry');
    shell.appendChild(debugEl);

    const renderDebug = () => {
      if (!debugEl) return;
      const d = window.__DEBUG__ ?? controller.getDebugTelemetry();
      const totalStems = controller.roster.creatures.length;
      const activeList = d.activeVoices.length ? d.activeVoices.join(',') : '-';
      const queuedList = d.queuedVoices.length ? d.queuedVoices.join(',') : '-';
      debugEl.textContent = [
        `bpm=${d.bpm} transport=${d.transportState} unlocked=${d.audioUnlocked} party=${d.danceParty} muted=${d.masterMuted}`,
        `active(${d.activeVoices.length})=[${activeList}]`,
        `queued(${d.queuedVoices.length})=[${queuedList}] stems=${d.loadedStems.length}/${totalStems} sources=${d.activeSourceCount ?? 0}`,
        `peakDb=${Number.isFinite(d.peakDb) ? d.peakDb.toFixed(1) : '-inf'} fps=${d.fps} coins=${d.coins} treats=${d.treats} lv=${d.level} unlocked=${d.unlockedCount} placed=${d.placedCount}`,
      ].join('\n');
    };
    renderDebug();
    debugIntervalId = window.setInterval(renderDebug, 400);
  }

  return () => {
    disposed = true;
    window.cancelAnimationFrame(rafId);
    if (toastTimeoutId !== null) window.clearTimeout(toastTimeoutId);
    if (debugIntervalId !== null) window.clearInterval(debugIntervalId);
    unsub();
    for (const evtName of BLOCKED_CANVAS_EVENTS) {
      shell.removeEventListener(evtName, stopCanvasLeak);
    }
    shell.removeEventListener('click', handleClick);
    window.removeEventListener('keydown', handleKeyDown);
    root.innerHTML = '';
  };
}
