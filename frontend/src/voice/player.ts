/**
 * One reply speaks at a time (Phase 3V). stop() pauses at once (acceptance 4: ≤ 300 ms) and frees
 * the audio, which is kept only in memory as a blob URL.
 */

type Listener = (playingId: string | null) => void;

let audio: HTMLAudioElement | null = null;
let url: string | null = null;
let playingId: string | null = null;
const listeners = new Set<Listener>();

function emit(): void {
  listeners.forEach((listener) => listener(playingId));
}

function release(): void {
  if (audio) {
    audio.onended = null;
    audio.onerror = null;
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
  }
  if (url) URL.revokeObjectURL(url);
  audio = null;
  url = null;
}

export const player = {
  get playingId(): string | null {
    return playingId;
  },

  async play(id: string, blob: Blob): Promise<void> {
    release();
    url = URL.createObjectURL(blob);
    audio = new Audio(url);
    playingId = id;
    audio.onended = () => player.stop();
    audio.onerror = () => player.stop();
    emit();
    try {
      await audio.play();
    } catch (error) {
      player.stop();
      throw error;
    }
  },

  stop(): void {
    release();
    if (playingId !== null) {
      playingId = null;
      emit();
    }
  },

  subscribe(listener: Listener): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};
