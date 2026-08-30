import { WS_BASE } from "./config";

export function beep(frequency = 880, duration = 0.18, volume = 0.35) {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = getSharedContext(Ctx);
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = frequency;
    osc.type = "square";
    gain.gain.value = volume;
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + duration);
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + duration);
  } catch {
    // audio blocked until user interaction; ignore
  }
}

let shared: AudioContext | null = null;
function getSharedContext(Ctx: typeof AudioContext): AudioContext {
  if (!shared) shared = new Ctx();
  if (shared.state === "suspended") void shared.resume();
  return shared;
}

export function wsUrl(path: string) {
  return `${WS_BASE}${path}`;
}
