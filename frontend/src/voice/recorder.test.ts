/** Acceptance 7 (automatic part): the microphone is opened only on start() and always released. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { AUDIO_CONSTRAINTS, MicrophoneError, Recorder } from "./recorder";

function fakeStream() {
  const track = { stop: vi.fn() };
  return { stream: { getTracks: () => [track] } as unknown as MediaStream, track };
}

class FakeAudioContext {
  static last: FakeAudioContext | null = null;
  constructor() {
    FakeAudioContext.last = this;
  }
  sampleRate = 48_000;
  destination = {};
  processor: { onaudioprocess: ((e: unknown) => void) | null; connect: () => void; disconnect: () => void } = {
    onaudioprocess: null, connect: vi.fn(), disconnect: vi.fn(),
  };
  closed = false;
  resume = vi.fn(async () => undefined);
  close = vi.fn(async () => { this.closed = true; });
  createMediaStreamSource = vi.fn(() => ({ connect: vi.fn(), disconnect: vi.fn() }));
  createScriptProcessor = vi.fn(() => this.processor);
}

function install(getUserMedia: () => Promise<MediaStream>) {
  FakeAudioContext.last = null;
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: vi.fn(getUserMedia) } });
  vi.stubGlobal("AudioContext", FakeAudioContext);
  return { context: () => FakeAudioContext.last! };
}

describe("Recorder", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("does not touch the microphone until start()", () => {
    install(async () => fakeStream().stream);
    const recorder = new Recorder();
    expect(recorder.active).toBe(false);
    expect(navigator.mediaDevices.getUserMedia).not.toHaveBeenCalled();
  });

  it("stops every track and closes audio when recording ends", async () => {
    const { stream, track } = fakeStream();
    const env = install(async () => stream);
    const recorder = new Recorder();
    await recorder.start();
    // the first 0.25 s (12 000 samples at 48 kHz) is dropped, then 0.1 s of voice is kept
    env.context().processor.onaudioprocess?.({ inputBuffer: { getChannelData: () => new Float32Array(16_800).fill(0.1) } });
    const wav = recorder.stop();
    expect(track.stop).toHaveBeenCalled();
    expect(env.context().closed).toBe(true);
    expect(recorder.active).toBe(false);
    expect(wav?.type).toBe("audio/wav");
    expect(wav?.size).toBe(44 + 1600 * 2); // 0.1 s at 48 kHz → 1600 samples at 16 kHz
  });

  it("F-14: asks for noise suppression, echo cancellation and automatic gain", async () => {
    install(async () => fakeStream().stream);
    await new Recorder().start();
    expect(navigator.mediaDevices.getUserMedia).toHaveBeenCalledWith({ audio: AUDIO_CONSTRAINTS });
    expect(AUDIO_CONSTRAINTS).toMatchObject({ echoCancellation: true, noiseSuppression: true, autoGainControl: true });
  });

  it("F-14: drops the first quarter second after the press (the tap, the microphone switching on)", async () => {
    const env = install(async () => fakeStream().stream);
    const recorder = new Recorder();
    await recorder.start();
    const feed = (samples: Float32Array) =>
      env.context().processor.onaudioprocess?.({ inputBuffer: { getChannelData: () => samples } });
    feed(new Float32Array(4096).fill(0.9)); // the tap
    feed(new Float32Array(4096).fill(0.9));
    const third = new Float32Array(4096).fill(0.9);
    third.fill(0.1, 12_000 - 8192); // the quarter second ends inside the third buffer
    feed(third);
    feed(new Float32Array(4800).fill(0.1));
    const wav = recorder.stop()!;
    const bytes = await new Promise<ArrayBuffer>((resolve) => {
      const reader = new FileReader(); // jsdom's Blob has no arrayBuffer()
      reader.onload = () => resolve(reader.result as ArrayBuffer);
      reader.readAsArrayBuffer(wav);
    });
    const samples = new Int16Array(bytes, 44);
    expect(samples.length).toBe((4096 * 3 - 12_000 + 4800) / 3); // 1 696 samples at 16 kHz
    expect(Math.max(...samples)).toBeLessThan(0.2 * 0x7fff); // no trace of the loud tap
  });

  it("releases the microphone on cancel and when audio setup fails", async () => {
    const first = fakeStream();
    install(async () => first.stream);
    const recorder = new Recorder();
    await recorder.start();
    recorder.cancel();
    expect(first.track.stop).toHaveBeenCalled();

    const second = fakeStream();
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: vi.fn(async () => second.stream) } });
    vi.stubGlobal(
      "AudioContext",
      class {
        constructor() {
          throw new Error("no audio");
        }
      },
    );
    await expect(new Recorder().start()).rejects.toEqual(new MicrophoneError("mic_unavailable"));
    expect(second.track.stop).toHaveBeenCalled();
  });

  it("reports a refused permission as mic_denied", async () => {
    install(async () => { throw new DOMException("no", "NotAllowedError"); });
    await expect(new Recorder().start()).rejects.toMatchObject({ code: "mic_denied" });
  });

  it("reports a missing microphone API as mic_unavailable", async () => {
    vi.stubGlobal("navigator", {});
    await expect(new Recorder().start()).rejects.toMatchObject({ code: "mic_unavailable" });
  });
});
