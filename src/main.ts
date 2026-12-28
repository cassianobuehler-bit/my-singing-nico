import rosterData from './config/roster.json';
import { SoundEngine } from './audio/SoundEngine';
import { GameController } from './game/GameController';
import { createUI } from './ui/UIController';
import type { RosterConfig } from './types';

const roster = rosterData as RosterConfig;

function bootstrap() {
  const gameContainer = document.getElementById('game-container');
  const uiRoot = document.getElementById('ui-root');
  if (!gameContainer || !uiRoot) {
    throw new Error('Missing #game-container or #ui-root mount elements.');
  }

  const soundEngine = new SoundEngine(roster);
  const controller = new GameController(gameContainer, roster, soundEngine);
  const unmountUI = createUI(uiRoot, controller, soundEngine);

  // Register deterministic live-audit hook for @quality-judge
  const updateDebugHook = () => {
    window.__DEBUG__ = controller.getDebugTelemetry();
  };
  updateDebugHook();
  const debugUnsub = controller.subscribe(updateDebugHook);

  // Register offline PWA service worker in production/HTTPS/localhost
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('./sw.js').catch((err) => {
        console.warn('Service worker registration skipped:', err);
      });
    });
  }

  window.addEventListener('beforeunload', () => {
    debugUnsub();
    unmountUI();
    controller.destroy();
    soundEngine.dispose();
  });
}

bootstrap();
