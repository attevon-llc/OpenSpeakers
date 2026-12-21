import type { BuiltinVoice } from './api/voices';
import { languageName } from './format';

/** Built-in voices by language, keeping the server's order. */
export function groupVoices(voices: BuiltinVoice[]): { label: string; voices: BuiltinVoice[] }[] {
  const groups = new Map<string, BuiltinVoice[]>();
  for (const voice of voices) {
    const group = groups.get(voice.language);
    if (group) group.push(voice);
    else groups.set(voice.language, [voice]);
  }
  return [...groups].map(([code, list]) => ({ label: languageName(code), voices: list }));
}

/** A long description is shown under the picker instead of inside the option. */
export function voiceLabel(voice: BuiltinVoice): string {
  const short = (voice.description?.length ?? 0) <= 20 ? voice.description : null;
  const notes = [voice.gender, short].filter(Boolean).join(', ');
  return notes ? `${voice.name} (${notes})` : voice.name;
}
