import type { BuiltinVoice, VoiceProfile } from './api/voices';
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

/** A saved voice belongs to no model: every model that clones or converts is offered all of them. */
export function savedFor(
  voices: VoiceProfile[],
  model: { cloning: boolean } | undefined
): VoiceProfile[] {
  return model?.cloning ? voices : [];
}

/** The model to open a saved voice in: the one it was made with, else one that can use it. */
export function modelToUse(
  voice: VoiceProfile,
  enabled: (id: string) => boolean
): string | undefined {
  const usable = voice.works_with.filter(enabled);
  return usable.includes(voice.model_id) ? voice.model_id : usable[0];
}
