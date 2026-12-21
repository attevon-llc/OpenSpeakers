/** Best voice match first; jobs without a score keep their order at the end. */
export function sortByMatch<T extends { speaker_similarity: number | null }>(jobs: T[]): T[] {
  return [...jobs].sort((a, b) => (b.speaker_similarity ?? -2) - (a.speaker_similarity ?? -2));
}
