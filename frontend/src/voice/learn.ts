/**
 * Phase 3V-2 (D-30): which words the owner fixed in recognised text before sending. Only a
 * word-for-word fix is learned (same number of words, at most three changed): a rewritten
 * sentence teaches nothing. Punctuation-only changes are ignored. JARVIS then asks before adding
 * any pair to the dictionary.
 */
import type { DictionaryPair } from "../api/voice";

const MAX_PAIRS = 3;
const MAX_CHARS = 50;
const EDGE = /^[\p{P}\p{S}]+|[\p{P}\p{S}]+$/gu;

const words = (text: string) => text.trim().split(/\s+/).filter(Boolean);
const bare = (word: string) => word.replace(EDGE, "");

export function fixedWords(heard: string, sent: string): DictionaryPair[] {
  const before = words(heard);
  const after = words(sent);
  if (!before.length || before.length !== after.length) return [];
  const pairs: DictionaryPair[] = [];
  for (let i = 0; i < before.length; i += 1) {
    const wrong = bare(before[i]);
    const right = bare(after[i]);
    if (!wrong || !right || wrong === right) continue;
    if (wrong.length > MAX_CHARS || right.length > MAX_CHARS) return [];
    if (!pairs.some((p) => p.wrong.toLowerCase() === wrong.toLowerCase())) pairs.push({ wrong, right });
  }
  return pairs.length <= MAX_PAIRS ? pairs : [];
}
