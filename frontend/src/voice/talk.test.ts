import { afterEach, describe, expect, it, vi } from "vitest";
import { fromPcm16, NeedsTouch, TalkClient, talkAudioSession, toPcm16, DUCK_VOLUME } from "./talk";

describe("PCM for the live conversation", () => {
  it("turns float samples into 16-bit little-endian and back", () => {
    const pcm = toPcm16(new Float32Array([0, 0.5, -0.5, 1, -1]));
    expect(pcm.byteLength).toBe(10);
    const view = new DataView(pcm);
    expect([view.getInt16(0, true), view.getInt16(2, true), view.getInt16(6, true), view.getInt16(8, true)]).toEqual([0, 16383, 32767, -32768]);
    const back = fromPcm16(pcm);
    expect(back[1]).toBeCloseTo(0.5, 3);
    expect(back[2]).toBeCloseTo(-0.5, 3);
  });

  it("clips samples outside −1…1", () => {
    const view = new DataView(toPcm16(new Float32Array([2, -2])));
    expect([view.getInt16(0, true), view.getInt16(2, true)]).toEqual([32767, -32768]);
  });
});

describe("coming back to the app (F-29)", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("asks for one press when iOS never answers for the microphone without a touch", async () => {
    vi.useFakeTimers();
    const stop = vi.fn();
    let give: (stream: MediaStream) => void = () => undefined;
    vi.stubGlobal("navigator", {
      mediaDevices: { getUserMedia: () => new Promise<MediaStream>((done) => { give = done; }) },
    });
    const talk = new TalkClient(() => undefined, () => undefined);
    const started = talk.start("W1", "auto", "C1", false);
    const failed = expect(started).rejects.toBeInstanceOf(NeedsTouch);
    await vi.advanceTimersByTimeAsync(3000);
    await failed;
    give({ getTracks: () => [{ stop }] } as unknown as MediaStream); // a late answer: the mic is turned off
    await vi.advanceTimersByTimeAsync(0);
    expect(stop).toHaveBeenCalled();
  });
});

describe("the iPhone's voice session (F-29, 4th check)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("asks for a two-way session, so Jarvis's own voice is not heard as the owner", () => {
    const audioSession = { type: "auto" };
    vi.stubGlobal("navigator", { audioSession });
    talkAudioSession();
    expect(audioSession.type).toBe("play-and-record");
  });

  it("does nothing where there is no such setting", () => {
    vi.stubGlobal("navigator", {});
    expect(() => talkAudioSession()).not.toThrow();
  });
});

describe("the first words after the microphone opens (F-29, D-48)", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("says «listening» only once the microphone's first second is over", async () => {
    vi.useFakeTimers();
    const node = { connect: () => undefined, disconnect: () => undefined, onaudioprocess: null };
    class FakeContext {
      state = "running";
      currentTime = 0;
      sampleRate = 48000;
      destination = {};
      resume = () => Promise.resolve();
      createMediaStreamSource = () => node;
      createScriptProcessor = () => node;
      createGain = () => ({ gain: { setValueAtTime: () => undefined }, connect: () => undefined, disconnect: () => undefined });
    }
    const sockets: { onmessage: ((message: { data: string }) => void) | null }[] = [];
    class FakeSocket {
      static OPEN = 1;
      readyState = 1;
      binaryType = "";
      onopen = null;
      onmessage = null;
      onclose = null;
      send = () => undefined;
      close = () => undefined;
      constructor() {
        sockets.push(this);
      }
    }
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: () => Promise.resolve({ getTracks: () => [] }) } });
    vi.stubGlobal("AudioContext", FakeContext);
    vi.stubGlobal("WebSocket", FakeSocket);
    const events: string[] = [];
    const talk = new TalkClient((event) => events.push(event.type), () => undefined);
    await talk.start("W1", "ru");
    sockets[0].onmessage!({ data: JSON.stringify({ type: "ready", model: "m", max_seconds: 600 }) });
    expect(events).toEqual(["ready"]);
    await vi.advanceTimersByTimeAsync(999);
    expect(events).toEqual(["ready"]);
    await vi.advanceTimersByTimeAsync(1);
    expect(events).toEqual(["ready", "listening"]);
  });
});

describe("«Закончить» (F-34)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("turns the microphone off at once and leaves the saving to the laptop", async () => {
    const node = { connect: () => undefined, disconnect: () => undefined, onaudioprocess: null };
    const closed: string[] = [];
    class FakeContext {
      state = "running";
      currentTime = 0;
      sampleRate = 48000;
      destination = {};
      resume = () => Promise.resolve();
      close = () => {
        closed.push("sound");
        return Promise.resolve();
      };
      createMediaStreamSource = () => node;
      createScriptProcessor = () => node;
      createGain = () => ({ gain: { setValueAtTime: () => undefined }, connect: () => undefined, disconnect: () => undefined });
    }
    const sent: string[] = [];
    class FakeSocket {
      static OPEN = 1;
      readyState = 1;
      binaryType = "";
      onopen = null;
      onmessage = null;
      onclose = null;
      send = (data: string) => void sent.push(data);
      close = () => void closed.push("socket");
    }
    const track = { stop: vi.fn() };
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: () => Promise.resolve({ getTracks: () => [track] }) } });
    vi.stubGlobal("AudioContext", FakeContext);
    vi.stubGlobal("WebSocket", FakeSocket);
    const talk = new TalkClient(() => undefined, () => undefined);
    await talk.start("W1", "ru");
    talk.end();
    expect(sent).toEqual([JSON.stringify({ type: "end" })]);
    expect(track.stop).toHaveBeenCalled(); // the microphone is off
    expect(closed).toEqual(["sound"]); // the sound too; the laptop closes the connection itself
  });
});

describe("the «Стоп» button (F-39)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("is silent at once and plays nothing more of that answer until the laptop has stopped it", async () => {
    const node = { connect: () => undefined, disconnect: () => undefined, onaudioprocess: null };
    const played: number[] = [];
    class FakeContext {
      state = "running";
      currentTime = 0;
      sampleRate = 48000;
      destination = {};
      resume = () => Promise.resolve();
      close = () => Promise.resolve();
      createMediaStreamSource = () => node;
      createScriptProcessor = () => node;
      createGain = () => ({ gain: { setValueAtTime: () => undefined }, connect: () => undefined, disconnect: () => undefined });
      createBuffer = (_channels: number, length: number) => {
        played.push(length);
        return { duration: 0.1, copyToChannel: () => undefined };
      };
      createBufferSource = () => ({ connect: () => undefined, start: () => undefined, stop: () => undefined, onended: null });
    }
    const sent: string[] = [];
    const sockets: FakeSocket[] = [];
    class FakeSocket {
      static OPEN = 1;
      readyState = 1;
      binaryType = "";
      onopen = null;
      onmessage: ((message: { data: unknown }) => void) | null = null;
      onclose = null;
      send = (data: string) => void sent.push(data);
      close = () => undefined;
      constructor() {
        sockets.push(this);
      }
    }
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: () => Promise.resolve({ getTracks: () => [{ stop: () => undefined }] }) } });
    vi.stubGlobal("AudioContext", FakeContext);
    vi.stubGlobal("WebSocket", FakeSocket);
    const speaking: boolean[] = [];
    const talk = new TalkClient(() => undefined, (on) => void speaking.push(on));
    await talk.start("W1", "ru");
    const audio = () => sockets[0]?.onmessage?.({ data: new ArrayBuffer(480) });
    audio();
    expect(played).toHaveLength(1);
    talk.stop();
    expect(speaking.at(-1)).toBe(false); // silent at once, on the phone itself
    expect(sent).toContain(JSON.stringify({ type: "stop" }));
    audio(); // still on its way from the laptop: not played
    expect(played).toHaveLength(1);
    sockets[0]?.onmessage?.({ data: JSON.stringify({ type: "interrupt" }) });
    audio(); // a new answer
    expect(played).toHaveLength(2);
  });
});

describe("quieter while the owner may be saying «стоп» (F-39)", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("turns Jarvis down at once, and back up if it was not «стоп» or the laptop never says", async () => {
    vi.useFakeTimers();
    const node = { connect: () => undefined, disconnect: () => undefined, onaudioprocess: null };
    const levels: number[] = [];
    const connected: unknown[] = [];
    const volume = { gain: { setValueAtTime: (level: number) => void levels.push(level) }, connect: () => undefined, disconnect: () => undefined };
    class FakeContext {
      state = "running";
      currentTime = 0;
      sampleRate = 48000;
      destination = {};
      resume = () => Promise.resolve();
      close = () => Promise.resolve();
      createMediaStreamSource = () => node;
      createScriptProcessor = () => node;
      createGain = () => volume;
      createBuffer = () => ({ duration: 0.1, copyToChannel: () => undefined });
      createBufferSource = () => ({ connect: (to: unknown) => void connected.push(to), start: () => undefined, stop: () => undefined, onended: null });
    }
    const sockets: FakeSocket[] = [];
    class FakeSocket {
      static OPEN = 1;
      readyState = 1;
      binaryType = "";
      onopen = null;
      onmessage: ((message: { data: unknown }) => void) | null = null;
      onclose = null;
      send = () => undefined;
      close = () => undefined;
      constructor() {
        sockets.push(this);
      }
    }
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: () => Promise.resolve({ getTracks: () => [] }) } });
    vi.stubGlobal("AudioContext", FakeContext);
    vi.stubGlobal("WebSocket", FakeSocket);
    const talk = new TalkClient(() => undefined, () => undefined);
    await talk.start("W1", "ru");
    const say = (type: string) => sockets[0]?.onmessage?.({ data: JSON.stringify({ type }) });
    sockets[0]?.onmessage?.({ data: new ArrayBuffer(480) });
    expect(connected).toEqual([volume]); // every answer plays through the volume
    say("duck");
    expect(levels).toEqual([DUCK_VOLUME]);
    say("unduck"); // his own voice or another phrase: loud again
    expect(levels).toEqual([DUCK_VOLUME, 1]);
    say("duck");
    say("interrupt"); // «стоп»: silent, and the next answer is loud
    expect(levels).toEqual([DUCK_VOLUME, 1, DUCK_VOLUME, 1]);
    say("duck");
    await vi.advanceTimersByTimeAsync(6000); // the laptop never said: loud again by itself
    expect(levels).toEqual([DUCK_VOLUME, 1, DUCK_VOLUME, 1, DUCK_VOLUME, 1]);
  });
});
