import { assetUrl, escapeHtml, getSafeInitials } from './helpers';

export const ICONS = {
  coin: `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
    <circle cx="12" cy="12" r="10" fill="#ffcf33" stroke="#8a4b08" stroke-width="2"/>
    <circle cx="12" cy="12" r="7" fill="#ffe985" stroke="#d9890b" stroke-width="1.3"/>
    <path d="M12.7 7.5v6.2a2 2 0 1 1-1.4-1.9V8.7l4.2-1.1v5.3a1.9 1.9 0 1 1-1.4-1.8V9.2z" fill="#b46308"/>
  </svg>`,
  treat: `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
    <path d="M5 12.5c0-4.2 3.1-7.5 7-7.5s7 3.3 7 7.5c0 3.7-2.6 6.5-7 6.5s-7-2.8-7-6.5z" fill="#ff9f43" stroke="#6b340e" stroke-width="2"/>
    <path d="M7.5 11.2c1.2-2.8 4.4-4 7.3-2.9" stroke="#fff3c9" stroke-width="2.1" stroke-linecap="round" fill="none"/>
    <circle cx="10.2" cy="13.5" r="1.2" fill="#8b4513"/>
    <circle cx="14.5" cy="12.8" r="1.2" fill="#8b4513"/>
    <circle cx="12.3" cy="15.8" r="1.0" fill="#ffd166"/>
  </svg>`,
  egg: `<svg viewBox="0 0 28 28" width="24" height="24" aria-hidden="true">
    <path d="M14 3.5c-4.5 0-8.5 6.4-8.5 12.2 0 4.9 3.6 8.8 8.5 8.8s8.5-3.9 8.5-8.8C22.5 9.9 18.5 3.5 14 3.5z" fill="#fff4cf" stroke="#5b3719" stroke-width="2.2"/>
    <circle cx="11" cy="13" r="2.2" fill="#ff9f1c"/>
    <circle cx="17.2" cy="16.5" r="2.6" fill="#2ec4b6"/>
    <circle cx="15" cy="9.5" r="1.6" fill="#ff5d8f"/>
    <path d="M10.2 8.2c.9-1.2 2-1.9 3-2.1" stroke="#fff" stroke-width="1.8" stroke-linecap="round" fill="none"/>
  </svg>`,
  bakery: `<svg viewBox="0 0 28 28" width="24" height="24" aria-hidden="true">
    <path d="M5 13c0-4 3.8-7 9-7s9 3 9 7v8a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 5 21v-8z" fill="#ffb86b" stroke="#5b3719" stroke-width="2.2"/>
    <path d="M8.5 14.5c0-2.8 2.4-4.8 5.5-4.8s5.5 2 5.5 4.8v4.5h-11v-4.5z" fill="#5e2f12"/>
    <path d="M14 12.2c1.6 1.5 2.2 2.8 2.2 4a2.2 2.2 0 0 1-4.4 0c0-1.2.6-2.5 2.2-4z" fill="#ffdf4d"/>
    <circle cx="9" cy="21" r="1" fill="#fff3d1"/>
    <circle cx="19" cy="21" r="1" fill="#fff3d1"/>
  </svg>`,
  mixer: `<svg viewBox="0 0 28 28" width="24" height="24" aria-hidden="true">
    <rect x="4" y="4.5" width="20" height="19" rx="5" fill="#7be0d6" stroke="#5b3719" stroke-width="2.2"/>
    <line x1="9" y1="9" x2="9" y2="19" stroke="#5b3719" stroke-width="2" stroke-linecap="round"/>
    <line x1="14" y1="9" x2="14" y2="19" stroke="#5b3719" stroke-width="2" stroke-linecap="round"/>
    <line x1="19" y1="9" x2="19" y2="19" stroke="#5b3719" stroke-width="2" stroke-linecap="round"/>
    <circle cx="9" cy="12" r="2.5" fill="#ff9f1c" stroke="#5b3719" stroke-width="1.6"/>
    <circle cx="14" cy="16.5" r="2.5" fill="#ff5d8f" stroke="#5b3719" stroke-width="1.6"/>
    <circle cx="19" cy="11" r="2.5" fill="#ffd166" stroke="#5b3719" stroke-width="1.6"/>
  </svg>`,
  shop: `<svg viewBox="0 0 28 28" width="24" height="24" aria-hidden="true">
    <circle cx="14" cy="10" r="3.2" fill="#ffd166" stroke="#5b3719" stroke-width="1.7"/>
    <circle cx="14" cy="5.8" r="2.6" fill="#ff84b2" stroke="#5b3719" stroke-width="1.6"/>
    <circle cx="18.2" cy="8.8" r="2.6" fill="#ff84b2" stroke="#5b3719" stroke-width="1.6"/>
    <circle cx="16.8" cy="13.5" r="2.6" fill="#ff84b2" stroke="#5b3719" stroke-width="1.6"/>
    <circle cx="11.2" cy="13.5" r="2.6" fill="#ff84b2" stroke="#5b3719" stroke-width="1.6"/>
    <circle cx="9.8" cy="8.8" r="2.6" fill="#ff84b2" stroke="#5b3719" stroke-width="1.6"/>
    <path d="M14 14v8.5" stroke="#2d8a4e" stroke-width="2.6" stroke-linecap="round"/>
    <path d="M14 18.5c-2.5-.5-4.3-2.2-4.6-2.2-.3 2.5 1.8 4.4 4.6 4.4z" fill="#46c46e" stroke="#265e34" stroke-width="1.2"/>
  </svg>`,
  party: `<svg viewBox="0 0 28 28" width="24" height="24" aria-hidden="true">
    <path d="M14 3.5l2.6 5.9 6.4.6-4.8 4.2 1.4 6.3L14 17.2l-5.6 3.3 1.4-6.3L5 10l6.4-.6L14 3.5z" fill="#ffe156" stroke="#5b3719" stroke-width="2" stroke-linejoin="round"/>
    <circle cx="22.5" cy="6" r="1.8" fill="#ff5d8f"/>
    <circle cx="5.5" cy="6.5" r="1.6" fill="#2ec4b6"/>
    <circle cx="21.5" cy="21" r="1.7" fill="#a855f7"/>
    <circle cx="7" cy="21.5" r="1.6" fill="#ff9f1c"/>
  </svg>`,
  soundOn: `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
    <path d="M4 9h4l5-4v14l-5-4H4V9z" fill="#fff8e6" stroke="#5b3719" stroke-width="2" stroke-linejoin="round"/>
    <path d="M16.2 8.7a4.5 4.5 0 0 1 0 6.6M18.9 6.2a8.2 8.2 0 0 1 0 11.6" stroke="#5b3719" stroke-width="2.2" stroke-linecap="round" fill="none"/>
  </svg>`,
  soundOff: `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
    <path d="M4 9h4l5-4v14l-5-4H4V9z" fill="#ffd9d9" stroke="#7f1d1d" stroke-width="2" stroke-linejoin="round"/>
    <path d="M16 9l5 6M21 9l-5 6" stroke="#b91c1c" stroke-width="2.4" stroke-linecap="round"/>
  </svg>`,
  close: `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
    <path d="M6.5 6.5l11 11M17.5 6.5l-11 11" stroke="currentColor" stroke-width="3.2" stroke-linecap="round"/>
  </svg>`,
  musicNote: `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
    <path d="M9 17.5a2.5 2.5 0 1 1-2-2.45V6.5l10-2.5v10.5a2.5 2.5 0 1 1-2-2.45V7.1l-6 1.5v8.9z" fill="currentColor"/>
  </svg>`,
  sparkle: `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
    <path d="M12 2l2.3 6.7L21 11l-6.7 2.3L12 20l-2.3-6.7L3 11l6.7-2.3L12 2z" fill="currentColor"/>
  </svg>`,
  paw: `<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
    <circle cx="6.5" cy="9.5" r="2.2" fill="currentColor"/>
    <circle cx="10.2" cy="6.2" r="2.2" fill="currentColor"/>
    <circle cx="14.6" cy="6.4" r="2.2" fill="currentColor"/>
    <circle cx="17.9" cy="10" r="2.1" fill="currentColor"/>
    <path d="M12 11.2c3.2 0 5.6 2.8 5.6 5.4 0 2.1-1.6 3.4-3.4 3.4-.9 0-1.5-.4-2.2-.4s-1.3.4-2.2.4c-1.8 0-3.4-1.3-3.4-3.4 0-2.6 2.4-5.4 5.6-5.4z" fill="currentColor"/>
  </svg>`,
  check: `<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
    <path d="M4 10.5l4 4 8-9" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
  </svg>`,
  star: `<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
    <path d="M10 1.8l2.5 5.1 5.6.8-4 3.9.9 5.6L10 14.6 5 17.2l.9-5.6-4-3.9 5.6-.8L10 1.8z" fill="currentColor"/>
  </svg>`,
  bolt: `<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
    <path d="M11.5 1.5L4 11h5.2L8.2 18.5 16 8.5h-5.3l.8-7z" fill="currentColor"/>
  </svg>`,
  unmuteAll: `<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
    <path d="M3.5 7.5h3L10.5 4v12l-4-3.5h-3v-5z" fill="currentColor"/>
    <path d="M13 6.8a4 4 0 0 1 0 6.4M15.4 4.7a6.8 6.8 0 0 1 0 10.6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" fill="none"/>
  </svg>`,
};

/**
 * Renders an asset <img> with a charming inline fallback chip that swaps in cleanly if
 * the PNG hasn't arrived yet (so zero broken-image icons ever appear).
 */
export function renderSmartImg(
  relativeSrc: string,
  alt: string,
  className: string,
  fallbackColor = '#ffcf5c',
  fallbackLabel?: string
): string {
  const safeAlt = escapeHtml(alt);
  const safeClass = escapeHtml(className);
  const safeColor = escapeHtml(fallbackColor);
  const label = escapeHtml(fallbackLabel ?? getSafeInitials(alt));
  return `<span class="msn-img-wrap ${safeClass}" style="--fallback-bg:${safeColor};">
    <img src="${escapeHtml(assetUrl(relativeSrc))}" alt="${safeAlt}" loading="eager" decoding="async" />
    <span class="msn-img-fallback" aria-hidden="true">${label}</span>
  </span>`;
}

/**
 * Attaches graceful error handlers to all `.msn-img-wrap img` elements inside a container.
 */
export function wireImageFallbacks(container: HTMLElement): void {
  const imgs = container.querySelectorAll<HTMLImageElement>('.msn-img-wrap img');
  imgs.forEach((img) => {
    const wrap = img.closest('.msn-img-wrap');
    if (!wrap) return;
    const markMissing = () => wrap.classList.add('is-fallback');
    const markLoaded = () => wrap.classList.remove('is-fallback');
    if (img.complete) {
      if (img.naturalWidth === 0) markMissing();
      else markLoaded();
    }
    img.addEventListener('error', markMissing, { once: true });
    img.addEventListener('load', markLoaded, { once: true });
  });
}

/**
 * Renders a tiny resource icon (tries real PNG first, falls back to crisp SVG icon).
 */
export function renderResourceIcon(kind: 'coin' | 'treat'): string {
  const src = kind === 'coin' ? './assets/island/coin.png' : './assets/island/treat.png';
  const fallback = kind === 'coin' ? ICONS.coin : ICONS.treat;
  return `<span class="msn-img-wrap msn-res-icon">
    <img src="${src}" alt="" />
    <span class="msn-img-fallback msn-svg-fallback" aria-hidden="true">${fallback}</span>
  </span>`;
}
