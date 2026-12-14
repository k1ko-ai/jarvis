/** Acceptance 4: «Стоп» stops at once; one reply speaks at a time; audio is freed. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { player } from "./player";

class FakeAudio {
  static created: FakeAudio[] = [];
  paused = true;
  onended: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public src: string) {
    FakeAudio.created.push(this);
  }
  play = vi.fn(async () => { this.paused = false; });
  pause = vi.fn(() => { this.paused = true; });
  removeAttribute = vi.fn();
  load = vi.fn();
}

describe("player", () => {
  beforeEach(() => {
    FakeAudio.created = [];
    vi.stubGlobal("Audio", FakeAudio);
    vi.stubGlobal("URL", { createObjectURL: vi.fn(() => "blob:fake"), revokeObjectURL: vi.fn() });
  });
  afterEach(() => {
    player.stop();
    vi.unstubAllGlobals();
  });

  it("stops at once and frees the audio", async () => {
    const changes: (string | null)[] = [];
    const unsubscribe = player.subscribe((id) => changes.push(id));
    await player.play("m1", new Blob(["x"]));
    const audio = FakeAudio.created[0];
    expect(audio.paused).toBe(false);

    const started = performance.now();
    player.stop();
    expect(performance.now() - started).toBeLessThan(300);
    expect(audio.paused).toBe(true);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:fake");
    expect(player.playingId).toBeNull();
    expect(changes).toEqual(["m1", null]);
    unsubscribe();
  });

  it("a new reply stops the one that is speaking", async () => {
    await player.play("m1", new Blob(["x"]));
    await player.play("m2", new Blob(["y"]));
    expect(FakeAudio.created[0].paused).toBe(true);
    expect(player.playingId).toBe("m2");
  });

  it("ending by itself clears the state", async () => {
    await player.play("m1", new Blob(["x"]));
    FakeAudio.created[0].onended?.();
    expect(player.playingId).toBeNull();
  });
});
