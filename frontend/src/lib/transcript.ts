/** Timed words of a transcript, and replacing a run of them for speech editing. */
export interface Word {
  start: number;
  end: number;
  word: string;
}

export function clock(seconds: number): string {
  const tenths = Math.round(seconds * 10);
  const rest = ((tenths % 600) / 10).toFixed(1).padStart(4, '0');
  return `${Math.floor(tenths / 600)}:${rest}`;
}

const join = (words: Word[]) =>
  words
    .map((w) => w.word.trim())
    .join(' ')
    .trim();

/** The new words get the old span's length, scaled by how much longer the text is. */
export function replaceWords(words: Word[], a: number, b: number, replacement: string) {
  const [from, to] = a <= b ? [a, b] : [b, a];
  const old = join(words.slice(from, to + 1));
  const fresh = replacement.trim();
  const start = words[from].start;
  const end = words[to].end;
  return {
    text: [join(words.slice(0, from)), fresh, join(words.slice(to + 1))].filter(Boolean).join(' '),
    start,
    end,
    duration: ((end - start) * Math.max(fresh.length, 1)) / Math.max(old.length, 1),
  };
}
