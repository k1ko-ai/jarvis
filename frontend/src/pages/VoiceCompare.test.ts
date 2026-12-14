import { describe, expect, it } from "vitest";
import { withFirst } from "../api/voice";
import { winner } from "./VoiceCompare";

describe("3V-2 comparison", () => {
  it("the engine with the most marks wins; ties keep the current order", () => {
    expect(winner({ azure: 1, openai: 0, elevenlabs: 3 }, ["azure", "openai", "elevenlabs"])).toBe("elevenlabs");
    expect(winner({ azure: 2, openai: 2, elevenlabs: 0 }, ["openai", "azure", "elevenlabs"])).toBe("openai");
    expect(winner({ azure: 0, openai: 0, elevenlabs: 0 }, ["azure", "openai", "elevenlabs"])).toBeNull();
  });

  it("the main engine goes first and the others stay as fallbacks", () => {
    expect(withFirst("elevenlabs")).toEqual(["elevenlabs", "azure", "openai"]);
  });
});
