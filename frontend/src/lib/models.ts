/** `offline`: the worker that serves the model is not running. */
export type ModelState = 'idle' | 'loading' | 'loaded' | 'unloading' | 'offline';
import type { Param } from './params';

/** `live`: fast and streaming. `quality`: larger and slower. */
export type Tier = 'live' | 'quality';

/** The `/api/models` fields the UI reads. */
export interface RawModel {
  id: string;
  name: string;
  description: string;
  help_text: string;
  license: string;
  tier: Tier;
  status: 'available' | Exclude<ModelState, 'idle'>;
  supports_cloning: boolean;
  supports_streaming: boolean;
  supports_speed: boolean;
  supports_pitch: boolean;
  supports_dialogue: boolean;
  dialogue_format: string;
  languages: string[];
  vram_gb: number;
  load_seconds: number | null;
  max_speakers: number;
  max_text_chars: number;
  speaker_note: string;
  hf_repo: string;
  params: Param[];
  tags: string[];
  tag_hint: string;
  seed: boolean;
  reference_max_seconds: number | null;
  reference_min_seconds: number | null;
  capabilities?: string[];
  enabled?: boolean;
}

export interface ModelInfo {
  id: string;
  name: string;
  description: string;
  help: string;
  license: string;
  tier: Tier;
  state: ModelState;
  cloning: boolean;
  streaming: boolean;
  speed: boolean;
  pitch: boolean;
  dialogue: boolean;
  dialogueFormat: string;
  languages: string[];
  vramGb: number;
  loadSeconds: number | null;
  maxSpeakers: number;
  maxTextChars: number;
  speakerNote: string;
  hfRepo: string;
  params: Param[];
  tags: string[];
  tagHint: string;
  seed: boolean;
  referenceMaxSeconds: number | null;
  referenceMinSeconds: number | null;
  capabilities: string[];
  enabled: boolean;
}

export interface ModelsStatus {
  gpu: { index: number; vram_used_gb: number | null; vram_total_gb: number | null };
  idle_unload_seconds: number;
  models: { id: string; state: ModelState }[];
}

export function normalizeModel(raw: RawModel): ModelInfo {
  return {
    id: raw.id,
    name: raw.name,
    description: raw.description,
    help: raw.help_text,
    license: raw.license,
    tier: raw.tier,
    state: raw.status === 'available' ? 'idle' : raw.status,
    cloning: raw.supports_cloning,
    streaming: raw.supports_streaming,
    speed: raw.supports_speed,
    pitch: raw.supports_pitch,
    dialogue: raw.supports_dialogue,
    dialogueFormat: raw.dialogue_format,
    languages: raw.languages,
    vramGb: raw.vram_gb,
    loadSeconds: raw.load_seconds,
    maxSpeakers: raw.max_speakers,
    maxTextChars: raw.max_text_chars,
    speakerNote: raw.speaker_note,
    hfRepo: raw.hf_repo,
    params: raw.params,
    tags: raw.tags,
    tagHint: raw.tag_hint,
    seed: raw.seed,
    referenceMaxSeconds: raw.reference_max_seconds,
    referenceMinSeconds: raw.reference_min_seconds,
    capabilities: raw.capabilities ?? [],
    enabled: raw.enabled ?? true,
  };
}

/** The status endpoint is the authority on what is in GPU memory. */
export function mergeStatus(models: ModelInfo[], status: ModelsStatus): ModelInfo[] {
  const states = new Map(status.models.map((m) => [m.id, m.state]));
  return models.map((m) => ({ ...m, state: states.get(m.id) ?? m.state }));
}

export function groupByTier(models: ModelInfo[]): { label: string; models: ModelInfo[] }[] {
  const groups = [
    { label: 'Live: fast, streaming', models: models.filter((m) => m.tier === 'live') },
    { label: 'Quality: larger, slower', models: models.filter((m) => m.tier === 'quality') },
  ];
  return groups.filter((g) => g.models.length > 0);
}

export const TIER_LABEL: Record<Tier, string> = { live: 'Live', quality: 'Quality' };

export const STATE_LABEL: Record<ModelState, string> = {
  idle: 'Not loaded',
  loading: 'Loading',
  loaded: 'Loaded',
  unloading: 'Unloading',
  offline: 'Offline',
};

export const STATE_CHIP: Record<ModelState, string> = {
  idle: '',
  loading: 'chip-warn',
  loaded: 'chip-success',
  unloading: 'chip-warn',
  offline: 'chip-danger',
};

/** Why the model takes no work now, in the server's words; empty when it does. */
export function offlineNote(model: Pick<ModelInfo, 'name' | 'state'> | undefined): string {
  return model?.state === 'offline' ? `The ${model.name} worker is not running` : '';
}

/** The model's name in a list, with the state that matters when choosing one. */
export function optionLabel({ name, state }: Pick<ModelInfo, 'name' | 'state'>): string {
  return state === 'loaded' || state === 'offline' ? `${name} (${state})` : name;
}
