/**
 * Encryption of the phone's offline cache (Phase 3M part 2, SECURITY_ARCHITECTURE §2c).
 *
 * The key is derived from the PIN and a random per-device salt with PBKDF2-SHA-256
 * (600 000 iterations); records are sealed with AES-256-GCM
 * with a fresh 96-bit IV per write. The key is non-extractable and lives only in memory while
 * the app is unlocked. Each record is bound to its name (additional data), so records cannot be
 * swapped with one another. A wrong PIN gives a key that fails the GCM check: nothing is read.
 */

export const PBKDF2_ITERATIONS = 600_000;
export const SALT_BYTES = 16;

export interface Sealed {
  iv: Uint8Array;
  data: Uint8Array;
}

export class WrongKey extends Error {
  constructor() {
    super("The PIN does not open this cache");
  }
}

const encoder = new TextEncoder();
const decoder = new TextDecoder();

export function cryptoAvailable(): boolean {
  return typeof crypto !== "undefined" && typeof crypto.subtle?.deriveKey === "function";
}

export function newSalt(): Uint8Array {
  return crypto.getRandomValues(new Uint8Array(SALT_BYTES));
}

export async function deriveKey(pin: string, salt: Uint8Array, iterations: number = PBKDF2_ITERATIONS): Promise<CryptoKey> {
  const material = await crypto.subtle.importKey("raw", encoder.encode(pin), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", hash: "SHA-256", salt: salt as BufferSource, iterations },
    material,
    { name: "AES-GCM", length: 256 },
    false, // never extractable: the key cannot be read out, only used
    ["encrypt", "decrypt"],
  );
}

export async function seal(key: CryptoKey, value: unknown, name: string): Promise<Sealed> {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv: iv as BufferSource, additionalData: encoder.encode(name) },
    key,
    encoder.encode(JSON.stringify(value)),
  );
  return { iv, data: new Uint8Array(data) };
}

export async function open<T>(key: CryptoKey, sealed: Sealed, name: string): Promise<T> {
  let plain: ArrayBuffer;
  try {
    plain = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: sealed.iv as BufferSource, additionalData: encoder.encode(name) },
      key,
      sealed.data as BufferSource,
    );
  } catch {
    throw new WrongKey();
  }
  return JSON.parse(decoder.decode(plain)) as T;
}
