/** "ai_suggestion" -> "Ai suggestion"; codes are shown readably without a lookup table. */
export function humanize(value: string): string {
  const text = value.replace(/[_.]/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}
