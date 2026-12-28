import { describe, expect, it } from 'vitest';

import { looksLikePlaceholder } from '../features/requirements/answerRules';
import { emptyReason } from '../features/requirements/emptyReason';
import type { Question } from '../shared/api/types';

describe('looksLikePlaceholder', () => {
  it.each(['test', 'Teste', 'test test.', 'test123', 'tesfasdfds', 'asdasd', 'aaaa', 'TBD', '...', '?', 'lorem ipsum'])('flags %j', (text) => {
    expect(looksLikePlaceholder(text)).toBe(true);
  });

  it.each(['', 'Yes', 'No', '19:00', '90 days', 'HTTPS', 'p95 < 2 s', 'Keep existing', 'Test users only', 'نعم', 'SAR 50,000',
    'Learners test their speaking every day.'])('accepts %j', (text) => {
    expect(looksLikePlaceholder(text)).toBe(false);
  });
});

describe('emptyReason', () => {
  const q = (key: string, section: string | null, status: string, final_answer: string | null = null) =>
    ({ id: key, key, section, status, final_answer }) as Question;

  it('names the answer that is unusable, not confirmed, missing, or simply silent', () => {
    expect(emptyReason('nfr', [q('Q-04', 'nfrs', 'confirmed', 'teste')]).text).toContain('Q-04 has no usable answer (“teste”)');
    expect(emptyReason('nfr', [q('Q-04', 'nfrs', 'answered')]).text).toContain('Q-04 not confirmed yet');
    expect(emptyReason('constraint', [q('Q-04', 'nfrs', 'confirmed', 'teste')]).text).toContain('No question was asked');
    expect(emptyReason('nfr', [q('Q-04', 'nfrs', 'confirmed', 'p95 under 2 s')]).text).toContain('found nothing for this in the confirmed answers (Q-04)');
  });
});
