import { afterEach, describe, expect, it } from "vitest";
import { measureScreen } from "./screen";

describe("screen info (F-8)", () => {
  afterEach(() => {
    delete (navigator as { standalone?: boolean }).standalone;
  });

  it("reports a browser tab, the window and the screen, and leaves no probe behind", () => {
    const before = document.body.childElementCount;
    const info = measureScreen();
    expect(info.standalone).toBe(false);
    expect(info.window).toEqual({ width: window.innerWidth, height: window.innerHeight });
    expect(info.screen).toEqual({ width: window.screen.width, height: window.screen.height });
    expect(Number.isInteger(info.top) && Number.isInteger(info.bottom)).toBe(true);
    expect(document.body.childElementCount).toBe(before);
  });

  it("recognises the iPhone Home Screen app", () => {
    (navigator as { standalone?: boolean }).standalone = true;
    expect(measureScreen().standalone).toBe(true);
  });
});
