import { describe, expect, it } from "vitest";
import { fixedWords } from "./learn";

describe("fixedWords (3V-2 dictionary learning)", () => {
  it("finds a word the owner fixed", () => {
    expect(fixedWords("джарис привет как дела", "Жарвис привет как дела")).toEqual([{ wrong: "джарис", right: "Жарвис" }]);
  });

  it("ignores punctuation and keeps case fixes of names", () => {
    expect(fixedWords("jarvis, salom!", "Jarvis salom")).toEqual([{ wrong: "jarvis", right: "Jarvis" }]);
    expect(fixedWords("Привет, как дела", "Привет как дела?")).toEqual([]);
  });

  it("learns nothing from a rewritten sentence", () => {
    expect(fixedWords("привет как дела", "здравствуй")).toEqual([]);
    expect(fixedWords("a b c d e", "v w x y z")).toEqual([]);
    expect(fixedWords("", "Жарвис")).toEqual([]);
  });

  it("asks once per wrong word", () => {
    expect(fixedWords("джарис и джарис", "Жарвис и Жарвис")).toEqual([{ wrong: "джарис", right: "Жарвис" }]);
  });
});
