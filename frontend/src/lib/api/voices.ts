import { matchTier } from '../format';
import { http } from './client';

export type ReferenceTextStatus = 'pending' | 'ready' | 'failed' | 'manual';

export interface VoiceProfile {
  id: string;
  name: string;
  /** The model it was saved with; any model in ``works_with`` can speak in it. */
  model_id: string;
  works_with: string[];
  /** Why each other cloning model cannot, by model id. */
  unfit: Record<string, string>;
  reference_audio_path: string;
  embedding_path: string | null;
  extra_info?: Record<string, unknown> | null;
  description?: string | null;
  tags?: string[];
  reference_text: string | null;
  reference_text_status: ReferenceTextStatus;
  reference_language: string | null;
  created_at: string;
  /** Mean speaker_similarity across completed jobs that used this profile.
   *  ``null`` when no scored jobs exist yet. */
  avg_similarity: number | null;
  /** Number of scored completed jobs contributing to ``avg_similarity``. */
  similarity_count: number;
  /** Timed transcript of the reference; null until it has been transcribed. */
  reference_segments: { start: number; end: number; text: string }[] | null;
  extra_references?: { id: string; reference_text: string | null }[];
}

export interface VoiceProfileUpdate {
  name?: string;
  description?: string;
  tags?: string[];
  reference_text?: string | null;
  reference_language?: string | null;
}

export interface VoiceListResponse {
  voices: VoiceProfile[];
  total: number;
}

export interface BuiltinVoice {
  id: string;
  name: string;
  language: string;
  gender: string | null;
  description: string | null;
  model_id: string;
}

export async function listVoices(modelId?: string): Promise<VoiceListResponse> {
  const res = await http.get<VoiceListResponse>('/voices', {
    params: modelId ? { model_id: modelId } : undefined,
  });
  return res.data;
}

export async function getVoice(voiceId: string): Promise<VoiceProfile> {
  const { data } = await http.get<VoiceProfile>(`/voices/${voiceId}`);
  return data;
}

export async function createVoiceProfile(
  name: string,
  modelId: string,
  referenceAudio: File,
  referenceText?: string
): Promise<VoiceProfile> {
  const form = new FormData();
  form.append('name', name);
  form.append('model_id', modelId);
  form.append('reference_audio', referenceAudio);
  if (referenceText) {
    form.append('reference_text', referenceText);
  }
  const res = await http.post<VoiceProfile>('/voices', form, { timeout: 120_000 });
  return res.data;
}

export async function createVoiceFromJob(
  jobId: string,
  name: string,
  modelId: string
): Promise<VoiceProfile> {
  const body = { job_id: jobId, name, model_id: modelId };
  return (await http.post<VoiceProfile>('/voices/from-job', body)).data;
}

export async function addVoiceClip(voiceId: string, clip: File): Promise<VoiceProfile> {
  const form = new FormData();
  form.append('reference_audio', clip);
  const path = `/voices/${voiceId}/clips`;
  return (await http.post<VoiceProfile>(path, form, { timeout: 120_000 })).data;
}

export async function deleteVoiceClip(voiceId: string, clipId: string): Promise<void> {
  await http.delete(`/voices/${voiceId}/clips/${clipId}`);
}

export async function updateVoice(
  voiceId: string,
  update: VoiceProfileUpdate
): Promise<VoiceProfile> {
  const { data } = await http.patch<VoiceProfile>(`/voices/${voiceId}`, update);
  return data;
}

/** Trigger a fresh ASR run for the profile. Server resets status to "pending". */
export async function transcribeVoice(voiceId: string): Promise<VoiceProfile> {
  const { data } = await http.post<VoiceProfile>(`/voices/${voiceId}/transcribe`);
  return data;
}

export async function deleteVoiceProfile(voiceId: string): Promise<void> {
  await http.delete(`/voices/${voiceId}`);
}

export async function listBuiltinVoices(modelId: string): Promise<BuiltinVoice[]> {
  const res = await http.get<BuiltinVoice[]>(`/voices/builtin/${modelId}`);
  return res.data;
}

export function getVoiceAudioUrl(voiceId: string): string {
  return `/api/voices/${voiceId}/audio`;
}

/** A saved voice that sounds like another; ``similarity`` is the cosine of their voiceprints. */
export interface VoiceMatch {
  voice_id: string;
  name: string;
  similarity: number;
}

/** The closest other saved voices, most similar first; null while the voice has no voiceprint yet. */
export async function similarVoices(voiceId: string, limit = 5): Promise<VoiceMatch[] | null> {
  const res = await http.get<VoiceMatch[]>(`/voices/${voiceId}/similar`, {
    params: { limit },
    validateStatus: (status) => status === 200 || status === 409,
  });
  return res.status === 409 ? null : res.data;
}

/** How long after it was saved a voice is "new", for the duplicate hint. */
export const NEW_VOICE_MS = 10 * 60_000;

/** The library voice a newly saved voice duplicates: its closest match, when that is the same speaker. */
export function duplicateOf(
  voice: Pick<VoiceProfile, 'created_at'>,
  matches: VoiceMatch[] | null,
  now: number
): VoiceMatch | null {
  const first = matches?.[0];
  const isNew = now - Date.parse(voice.created_at) < NEW_VOICE_MS;
  return isNew && first && matchTier(first.similarity).label === 'Same speaker' ? first : null;
}
