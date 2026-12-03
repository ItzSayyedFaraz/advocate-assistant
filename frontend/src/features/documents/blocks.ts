/** Stable random id for a new paragraph (comments and diffs follow it). */
export function newBlockId(): string {
  const bytes = new Uint8Array(6);
  crypto.getRandomValues(bytes);
  return `p${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`;
}
