/** Model-specific generation parameters, sent in `extra`. Data, so a new model is a row. */
export type Param =
  | {
      key: string;
      label: string;
      kind: 'range';
      min: number;
      max: number;
      step: number;
      value: number;
      hint?: string;
    }
  | { key: string; label: string; kind: 'text'; placeholder: string; max: number }
  | { key: string; label: string; kind: 'toggle'; value: boolean }
  | { key: string; label: string; kind: 'choice'; value: number; options: [number, string][] };

export type ParamValues = Record<string, number | string | boolean>;

const range = (
  key: string,
  label: string,
  min: number,
  max: number,
  step: number,
  value: number,
  hint?: string
): Param => ({ key, label, kind: 'range', min, max, step, value, hint });

const text = (key: string, label: string, max: number, placeholder: string): Param => ({
  key,
  label,
  kind: 'text',
  max,
  placeholder,
});

export const MODEL_PARAMS: Record<string, Param[]> = {
  vibevoice: [
    range('cfg_scale', 'Voice clarity', 1, 3, 0.1, 1.5, 'Higher follows the preset more closely'),
    range('ddpm_steps', 'Quality steps', 3, 10, 1, 5, 'More is better and slower'),
  ],
  'vibevoice-1.5b': [
    range('cfg_scale', 'Voice clarity', 0.1, 10, 0.1, 3, 'Higher matches the reference more'),
    range('ddpm_steps', 'Quality steps', 1, 50, 1, 20, 'More is better and slower'),
    {
      key: 'speaker_id',
      label: 'Speaker',
      kind: 'choice',
      value: 0,
      options: [
        [0, 'Speaker 0'],
        [1, 'Speaker 1'],
      ],
    },
  ],
  'fish-speech-s2': [
    range('temperature', 'Expressiveness', 0.1, 1.5, 0.05, 0.7),
    range('top_p', 'Variation', 0.5, 1, 0.01, 0.8),
    range('repetition_penalty', 'Anti-repetition', 1, 1.5, 0.01, 1.1),
  ],
  'qwen3-tts': [text('instruct', 'Speaking style', 300, 'Speak in a warm, friendly tone')],
  chatterbox: [
    range('exaggeration', 'Exaggeration', 0, 1, 0.05, 0.5, 'Higher is more expressive'),
    range('cfg_weight', 'Pacing control', 0, 1, 0.05, 0.5),
    range('temperature', 'Temperature', 0.1, 1.5, 0.05, 0.8),
    range('top_p', 'Top-p', 0.1, 1, 0.05, 1),
    range('min_p', 'Min-p', 0, 0.5, 0.01, 0.05),
    range('repetition_penalty', 'Anti-repetition', 1, 2, 0.05, 1.2),
  ],
  'orpheus-3b': [
    range('temperature', 'Temperature', 0, 1, 0.05, 0.6),
    range('top_p', 'Top-p', 0, 1, 0.05, 0.95),
  ],
  'f5-tts': [
    text('ref_text', 'Reference transcript override', 300, 'Uses the voice transcript if empty'),
    range('nfe_step', 'Quality steps', 8, 64, 1, 32),
    range('cfg_strength', 'Reference strength', 0.5, 4, 0.1, 2),
    range('sway_sampling_coef', 'Sway sampling', -1, 1, 0.1, -1),
    range('target_rms', 'Loudness (RMS)', 0.05, 0.3, 0.01, 0.1),
    { key: 'remove_silence', label: 'Remove silence', kind: 'toggle', value: false },
  ],
  'dia-1b': [
    range('cfg_scale', 'Guidance', 1, 10, 0.1, 4),
    range('temperature', 'Temperature', 0.1, 2.5, 0.05, 1.8),
    range('top_p', 'Top-p', 0.5, 1, 0.01, 0.9),
    range('cfg_filter_top_k', 'Top-k filter', 10, 200, 1, 50),
  ],
  'cosyvoice-2': [
    text('ref_text', 'Reference transcript', 300, 'What is said in the reference audio'),
    text('instruct', 'Speaking style', 200, 'Speak softly and gently'),
  ],
  'parler-tts': [
    text(
      'description',
      'Voice description',
      500,
      'A woman speaks clearly at a moderate pace in a quiet room'
    ),
  ],
};

export const MODEL_TAGS: Record<string, string[]> = {
  'fish-speech-s2': ['[whisper]', '[excited]', '[angry]', '[sad]', '[laughs]', '[sighs]'],
  chatterbox: ['[laugh]', '[cough]', '[sigh]', '[gasp]'],
  'orpheus-3b': ['<laugh>', '<chuckle>', '<sigh>', '<cough>', '<gasp>', '<yawn>'],
  'dia-1b': ['(laughs)', '(sighs)', '(coughs)', '(clears throat)', '(whispers)'],
};

export function defaultValues(modelId: string): ParamValues {
  return Object.fromEntries(
    (MODEL_PARAMS[modelId] ?? []).map((p) => [p.key, p.kind === 'text' ? '' : p.value])
  );
}

/** Empty text is left out; a blank or non-numeric seed means random. */
export function buildExtra(values: ParamValues, seed: string): Record<string, unknown> {
  const extra: Record<string, unknown> = Object.fromEntries(
    Object.entries(values).filter(([, v]) => v !== '')
  );
  const parsed = Number(seed.trim());
  if (seed.trim() && Number.isFinite(parsed)) extra.seed = Math.trunc(parsed);
  return extra;
}
