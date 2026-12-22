import { describe, expect, it } from "vitest";
import i18n from "../i18n";
import { profileChange } from "./ActivityPage";
import { refusalText } from "./ProfilePage";

describe("profile refusals and Journal lines (L-2)", () => {
  it("names the kind of value or the limit, never the text", () => {
    const t = i18n.t.bind(i18n) as unknown as (key: string, values?: Record<string, unknown>) => string;
    expect(refusalText({ profile: "dreams", field: "services", reason: "card" }, t)).toBe("Это нельзя хранить в профиле: похоже на номер карты");
    expect(refusalText({ profile: "dreams", field: "phone", limit: 200, used: 214 }, t)).toBe("Сократите до 200 знаков");
    expect(refusalText({ profile: "dreams", field: "total", limit: 8000, used: 8312 }, t)).toBe("Профиль переполнен: сейчас 8312 из 8000, сократите другие поля");
  });

  it("writes Journal lines from the data alone", () => {
    expect(profileChange("profile.rejected", { profile: "owner", field: "priorities", reason: "password" })).toBe(
      "отказ — похоже на пароль или PIN, поле «Приоритеты»",
    );
    expect(profileChange("profile.updated", { profile: "dreams", version: 2, source: "settings", fields: ["goals_2027"] })).toBe(
      "DREAMS Visa Consulting · версия 2 · в Настройках · поля: Цели 2027",
    );
    expect(profileChange("profile.rolled_back", { profile: "dreams", version: 4, to_version: 1, source: "rollback" })).toBe(
      "DREAMS Visa Consulting · к версии 1 (новая версия 4)",
    );
    expect(profileChange("profile.confirmed", { profile: "owner", version: 1, source: "interview", fields: ["name"] })).toBe(
      "Владелец · версия 1 · из анкеты",
    );
  });
});
