import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown } from "./Markdown";

describe("Markdown", () => {
  it("renders formatting but drops raw HTML and scripts", () => {
    const { container } = render(
      <Markdown text={'**bold** <script>alert(1)</script><img src=x onerror="alert(1)"> [x](javascript:alert(1))'} />,
    );
    expect(container.querySelector("strong")?.textContent).toBe("bold");
    expect(container.querySelector("script")).toBeNull();
    expect(container.innerHTML).not.toContain("onerror");
    expect(container.innerHTML).not.toContain("javascript:");
  });

  it("never loads images from model output", () => {
    const { container } = render(<Markdown text="![tracker](https://example.invalid/pixel.png)" />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("a")?.getAttribute("rel")).toContain("noreferrer");
  });
});
