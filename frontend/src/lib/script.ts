/** Editing a script of speaker turns. The server validates it again. */
export interface Turn {
  speaker: number;
  text: string;
}

export interface Script {
  turns: Turn[];
  speakers: number;
}

export const MAX_TURNS = 500;

// "[S2] text", "Speaker 1: text" or "Ada Lovelace: text".
const LABEL = /^\s*(?:(\[S\d\])|(\p{Lu}[\p{L}\d.'-]*(?: [\p{L}\d.'-]+){0,2}):(?=\s|$))\s*(.*)$/u;

const paragraphs = (text: string) =>
  text
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean);

/**
 * Pasted text as turns. Labelled text (names or [S1] tags) starts a turn at each label;
 * anything else becomes one turn per paragraph.
 */
export function parseScript(pasted: string, maxSpeakers: number): Script {
  const lines = pasted
    .replace(/\s*(\[S\d\])/g, '\n$1')
    .trim()
    .split('\n');
  if (!LABEL.test(lines[0])) {
    const turns = paragraphs(pasted).map((text) => ({ speaker: 0, text }));
    return { turns, speakers: turns.length ? 1 : 0 };
  }
  const names: string[] = [];
  const turns: Turn[] = [];
  for (const line of lines) {
    const match = LABEL.exec(line);
    if (match) {
      const name = match[1] ?? match[2];
      if (!names.includes(name)) names.push(name);
      turns.push({ speaker: names.indexOf(name), text: match[3] });
    } else {
      turns[turns.length - 1].text += `\n${line}`;
    }
  }
  if (names.length > maxSpeakers) {
    throw new Error(`The script names ${names.length} speakers; the limit is ${maxSpeakers}`);
  }
  return {
    turns: turns.map((t) => ({ ...t, text: t.text.trim() })).filter((t) => t.text),
    speakers: names.length,
  };
}

/** One turn per paragraph, the speakers taking them in order. */
export function rotate(turns: Turn[], speakers: number): Turn[] {
  return turns
    .flatMap((t) => paragraphs(t.text))
    .map((text, i) => ({ speaker: i % speakers, text }));
}

export function move<T>(items: T[], index: number, by: -1 | 1): T[] {
  const to = index + by;
  if (to < 0 || to >= items.length) return items;
  const next = [...items];
  [next[index], next[to]] = [next[to], next[index]];
  return next;
}

export function removeSpeaker<T extends Turn>(turns: T[], removed: number): T[] {
  return turns.map((t) => ({
    ...t,
    speaker: t.speaker === removed ? 0 : t.speaker - (t.speaker > removed ? 1 : 0),
  }));
}

/** What will be spoken, for the length limit (the server counts the same way). */
export function scriptText(turns: Turn[]): string {
  return turns.map((t) => t.text.trim()).join('');
}
