/** Multi-speaker scripts: Dia writes `[S1] text`, VibeVoice one `Speaker 0: text` per line. */
export interface Turn {
  speaker: 0 | 1;
  text: string;
}

export function formatScript(format: string, turns: Turn[]): string {
  const dia = format === 'dia';
  return turns
    .filter((t) => t.text.trim())
    .map((t) => `${dia ? `[S${t.speaker + 1}] ` : `Speaker ${t.speaker}: `}${t.text.trim()}`)
    .join(dia ? ' ' : '\n');
}

/** Text without speaker markers becomes one turn, so switching modes loses nothing. */
export function parseScript(script: string): Turn[] {
  const parts = script.split(/(\[S[12]\]|Speaker [01]:)/);
  const turns: Turn[] = [];
  if (parts[0].trim()) turns.push({ speaker: 0, text: parts[0].trim() });
  for (let i = 1; i < parts.length; i += 2) {
    const speaker = parts[i] === '[S2]' || parts[i] === 'Speaker 1:' ? 1 : 0;
    turns.push({ speaker, text: parts[i + 1].trim() });
  }
  return turns;
}
