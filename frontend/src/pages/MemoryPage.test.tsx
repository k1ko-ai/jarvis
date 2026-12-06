import { render } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";
import i18n from "../i18n";
import { MemoryBadge } from "./MemoryPage";

describe("memory badges", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("ru");
  });

  it.each([
    [{ kind: "fact", status: "active" }, "✅ факт"],
    [{ kind: "preference", status: "active" }, "✅ факт"],
    [{ kind: "assumption", status: "active" }, "💭 предположение"],
    [{ kind: "fact", status: "outdated" }, "⏳ устарело"],
    [{ kind: "assumption", status: "pending_review" }, "❓ на проверке"],
  ] as const)("%o shows %s", (item, label) => {
    const { container } = render(<MemoryBadge item={item} />);
    expect(container.textContent).toBe(label);
  });

  it("the icon is decorative: screen readers get the word only", () => {
    const { container } = render(<MemoryBadge item={{ kind: "fact", status: "outdated" }} />);
    expect(container.querySelector("[aria-hidden=true]")?.textContent).toBe("⏳ ");
  });
});
