import { describe, expect, it } from 'vitest';
import { sortByMatch } from './jobs';

describe('sortByMatch', () => {
  it('puts the best match first and unscored jobs last', () => {
    const jobs = [
      { speaker_similarity: null },
      { speaker_similarity: 0.2 },
      { speaker_similarity: 0.8 },
    ];
    expect(sortByMatch(jobs).map((j) => j.speaker_similarity)).toEqual([0.8, 0.2, null]);
  });
});
