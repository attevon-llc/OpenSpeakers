/** Model-specific generation settings, sent in `extra`. The schema comes from `/api/models`. */
export interface Param {
  key: string;
  label: string;
  type: 'range' | 'text' | 'toggle' | 'voice';
  min?: number | null;
  max?: number | null;
  step?: number | null;
  default?: number | boolean | null;
  max_length?: number | null;
  placeholder?: string | null;
  hint?: string | null;
  examples?: string[] | null;
  /** Only used with a built-in voice, or only with a saved one. */
  applies?: 'preset' | 'clone' | null;
}

export type ParamValues = Record<string, number | string | boolean>;
export type VoiceKind = 'preset' | 'clone';

export function visibleParams(params: Param[], kinds: VoiceKind[]): Param[] {
  return params.filter((p) => !p.applies || kinds.includes(p.applies));
}

export function defaultValues(params: Param[]): ParamValues {
  return Object.fromEntries(params.map((p) => [p.key, p.default ?? '']));
}

/** Empty text is left out; a blank or non-numeric seed means random. */
export function buildExtra(
  params: Param[],
  values: ParamValues,
  seed: string,
  kinds: VoiceKind[]
): Record<string, unknown> {
  const extra: Record<string, unknown> = Object.fromEntries(
    visibleParams(params, kinds)
      .map((p) => [p.key, values[p.key]] as const)
      .filter(([, v]) => v !== undefined && v !== '')
  );
  const parsed = Number(seed.trim());
  if (seed.trim() && Number.isFinite(parsed)) extra.seed = Math.trunc(parsed);
  return extra;
}
