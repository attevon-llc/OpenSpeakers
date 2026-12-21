import { describe, expect, it } from 'vitest';
import { buildExtra, defaultValues, visibleParams, type Param } from './params';

const PARAMS: Param[] = [
  { key: 'temperature', label: 'T', type: 'range', min: 0, max: 1, step: 0.1, default: 0.6 },
  { key: 'instruct', label: 'Style', type: 'text', applies: 'preset' },
  { key: 'x_vector_only', label: 'X', type: 'toggle', default: false, applies: 'clone' },
  { key: 'blend_voice', label: 'Blend', type: 'voice' },
];

describe('params', () => {
  it('defaults are sent and empty text is not', () => {
    const values = defaultValues(PARAMS);
    expect(buildExtra(PARAMS, values, '', ['preset'])).toEqual({ temperature: 0.6 });
  });

  it('sends only what applies to the chosen kind of voice', () => {
    const values = { ...defaultValues(PARAMS), instruct: 'softly', x_vector_only: true };
    expect(buildExtra(PARAMS, values, '', ['preset'])).toEqual({
      temperature: 0.6,
      instruct: 'softly',
    });
    expect(buildExtra(PARAMS, values, '', ['clone'])).toEqual({
      temperature: 0.6,
      x_vector_only: true,
    });
    expect(visibleParams(PARAMS, ['preset', 'clone'])).toHaveLength(4);
  });

  it('adds a numeric seed only', () => {
    expect(buildExtra([], {}, ' 12 ', ['preset'])).toEqual({ seed: 12 });
    expect(buildExtra([], {}, 'abc', ['preset'])).toEqual({});
  });
});
