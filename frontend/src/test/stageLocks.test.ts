import { describe, expect, it } from 'vitest';

import { lockedByProgress } from '../features/requirements/shared';

const at = (stage: string, is_locked = false) => ({ stage, is_locked });

describe('stage locks', () => {
  it('opens the current stage and the ones before it, never the ones after', () => {
    expect(lockedByProgress('intake', at('stakeholders'))).toBe(false);
    expect(lockedByProgress('stakeholders', at('stakeholders'))).toBe(false);
    expect(lockedByProgress('discovery', at('stakeholders'))).toBe(true);
    expect(lockedByProgress('handoff', at('generation'))).toBe(true);
  });

  it('opens AI analysis from intake, where the analysis is started', () => {
    expect(lockedByProgress('ai_analysis', at('intake'))).toBe(false);
    expect(lockedByProgress('stakeholders', at('intake'))).toBe(true);
  });

  it('opens Handoff only once the approved baseline is locked', () => {
    expect(lockedByProgress('handoff', at('approval'))).toBe(true);
    expect(lockedByProgress('handoff', at('approval', true))).toBe(false);
  });
});
