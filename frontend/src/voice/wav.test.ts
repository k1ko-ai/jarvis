import { describe, expect, it } from "vitest";
import { encodeWav, joinChunks, resample, TARGET_RATE } from "./wav";

describe("WAV encoder", () => {
  it("writes a 16 kHz mono 16-bit PCM header", () => {
    const view = new DataView(encodeWav(new Float32Array(TARGET_RATE)));
    const text = (offset: number) => String.fromCharCode(...Array.from({ length: 4 }, (_, i) => view.getUint8(offset + i)));
    expect([text(0), text(8), text(12), text(36)]).toEqual(["RIFF", "WAVE", "fmt ", "data"]);
    expect(view.getUint16(20, true)).toBe(1); // PCM
    expect(view.getUint16(22, true)).toBe(1); // mono
    expect(view.getUint32(24, true)).toBe(16_000);
    expect(view.getUint16(34, true)).toBe(16);
    expect(view.getUint32(40, true)).toBe(TARGET_RATE * 2);
    expect(view.byteLength).toBe(44 + TARGET_RATE * 2);
  });

  it("clamps samples to the 16-bit range", () => {
    const view = new DataView(encodeWav(new Float32Array([2, -2, 0.5])));
    expect(view.getInt16(44, true)).toBe(32767);
    expect(view.getInt16(46, true)).toBe(-32768);
    expect(view.getInt16(48, true)).toBe(16383);
  });

  it("resamples 48 kHz to 16 kHz by averaging", () => {
    const input = new Float32Array(48_000).fill(0.25);
    const output = resample(input, 48_000);
    expect(output.length).toBe(16_000);
    expect(output[100]).toBeCloseTo(0.25);
    expect(resample(input, 16_000)).toBe(input);
  });

  it("joins recorded chunks in order", () => {
    expect(Array.from(joinChunks([new Float32Array([1, 2]), new Float32Array([3])]))).toEqual([1, 2, 3]);
  });
});
