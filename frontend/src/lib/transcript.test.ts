import { describe, expect, it } from 'vitest';
import { clock, replaceWords } from './transcript';

const WORDS = [
  { start: 0, end: 0.5, word: ' Call' },
  { start: 0.5, end: 0.8, word: ' me' },
  { start: 0.8, end: 1.6, word: ' nature.' },
];

describe('clock', () => {
  it('writes minutes, seconds and tenths', () => {
    expect(clock(0)).toBe('0:00.0');
    expect(clock(75.25)).toBe('1:15.3');
  });
});

describe('replaceWords', () => {
  it('gives the new text, the span and a length in proportion', () => {
    const edit = replaceWords(WORDS, 2, 2, 'an optimist.');
    expect(edit.text).toBe('Call me an optimist.');
    expect(edit.start).toBe(0.8);
    expect(edit.end).toBe(1.6);
    expect(edit.duration).toBeCloseTo((0.8 * 12) / 7);
  });

  it('takes the two ends in either order', () => {
    expect(replaceWords(WORDS, 1, 0, 'Name').text).toBe('Name nature.');
  });
});
