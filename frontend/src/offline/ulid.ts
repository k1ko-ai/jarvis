/** ULID: 48-bit time + 80 random bits, Crockford base32 (26 characters, sorts by time).
 *  The phone makes one for every message or task it queues offline; the laptop uses it to
 *  recognise a repeat (client_msg_id, client_task_id). */
const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

export function ulid(now: number = Date.now()): string {
  let time = "";
  let rest = now;
  for (let i = 0; i < 10; i++) {
    time = ALPHABET[rest % 32] + time;
    rest = Math.floor(rest / 32);
  }
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  let random = "";
  for (const byte of bytes) random += ALPHABET[byte % 32];
  return time + random;
}
