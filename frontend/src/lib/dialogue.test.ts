import { describe, expect, it } from 'vitest';
import { formatScript, parseScript, type Turn } from './dialogue';

describe('dialogue', () => {
  it.each(['dia', 'vibevoice'])('round-trips a %s script', (format) => {
    const turns: Turn[] = [
      { speaker: 0, text: 'Hi' },
      { speaker: 1, text: 'Hello' },
    ];
    expect(parseScript(formatScript(format, turns))).toEqual(turns);
  });

  it('keeps plain text as the first turn', () => {
    expect(parseScript(' Just this. ')).toEqual([{ speaker: 0, text: 'Just this.' }]);
  });
});
