import { describe, expect, it } from 'vitest';
import { phaseFromEvent } from './generation.svelte';

describe('phaseFromEvent', () => {
  it('shows loading while the model loads', () => {
    expect(phaseFromEvent({ type: 'progress', step: 'model_loading', percent: 0 }, 'queued')).toBe(
      'loading'
    );
  });

  it('moves on once the model is loaded', () => {
    expect(
      phaseFromEvent({ type: 'progress', step: 'model_loading', percent: 100 }, 'loading')
    ).toBe('generating');
  });

  it('ignores status messages', () => {
    expect(phaseFromEvent({ type: 'status' }, 'loading')).toBe('loading');
  });
});
