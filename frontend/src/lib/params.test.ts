import { describe, expect, it } from 'vitest';
import { buildExtra, defaultValues } from './params';

describe('params', () => {
  it('defaults are sent and empty text is not', () => {
    expect(buildExtra(defaultValues('cosyvoice-2'), '')).toEqual({});
    expect(buildExtra(defaultValues('orpheus-3b'), '')).toEqual({
      temperature: 0.6,
      top_p: 0.95,
    });
  });

  it('adds a numeric seed only', () => {
    expect(buildExtra({}, ' 12 ')).toEqual({ seed: 12 });
    expect(buildExtra({}, 'abc')).toEqual({});
  });
});
