/*
 * Spots answers that are only test or random text ("test", "tesfasdfds"). Fixed rules run in the
 * browser, not a model call. It only ever warns: the person can always go on, because a short
 * answer can be right.
 */

const FILLER = new Set([
  'test', 'teste', 'tests', 'tested', 'testing', 'tester', 'tes', 'tst', 'tbd', 'tbc', 'todo', 'abc', 'xyz', 'foo', 'bar',
  'baz', 'dummy', 'lorem', 'ipsum', 'blah', 'bla', 'placeholder',
]);

/** Random typing: one letter repeated, a run along the keyboard, or five consonants in a row. */
function isMash(word: string): boolean {
  if (/^(.)\1{2,}$/u.test(word)) return true;
  // Acronyms ("HTTPS") and anything with a digit ("p95") are real words here.
  if (/\d/.test(word) || word === word.toUpperCase()) return false;
  const w = word.toLowerCase();
  return /^(asd|sdf|dfg|fgh|ghj|hjk|jkl|zxc|xcv|qwe)/.test(w) || /[bcdfghjklmnpqrstvwxz]{5}/.test(w);
}

/** True when nothing in the text says anything: every word is filler or random typing. */
export function looksLikePlaceholder(text: string): boolean {
  if (!text.trim()) return false;
  const words = text.match(/[\p{L}\p{M}\p{N}]+/gu) ?? [];
  return words.every((w) => FILLER.has(w.toLowerCase().replace(/\d+$/, '')) || isMash(w));
}
