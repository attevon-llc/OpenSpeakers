import { http } from './client';

export type JobStatus = 'pending' | 'running' | 'complete' | 'failed' | 'cancelled';

export interface GenerateRequest {
  model_id: string;
  text: string;
  voice_id?: string | null;
  speed?: number;
  pitch?: number;
  language?: string;
  output_format?: 'wav' | 'mp3' | 'ogg';
  extra?: Record<string, unknown>;
}

export interface ScriptRequest extends Omit<GenerateRequest, 'text' | 'voice_id'> {
  speakers: { voice_id: string | null }[];
  turns: { speaker: number; text: string }[];
}

/** What a script job keeps in `parameters.script`. */
export interface JobScript {
  speakers: (string | null)[];
  turns: [speaker: number, text: string][];
}

export interface GenerateResponse {
  job_id: string;
  status: JobStatus;
  message: string;
}

export interface TTSJob {
  id: string;
  model_id: string;
  text: string;
  voice_id: string | null;
  voice_profile_id: string | null;
  parameters: Record<string, unknown> | null;
  status: JobStatus;
  error_message: string | null;
  output_path: string | null;
  duration_seconds: number | null;
  processing_time_ms: number | null;
  created_at: string;
  completed_at: string | null;
  batch_id: string | null;
  speaker_similarity: number | null;
}

export interface JobListResponse {
  jobs: TTSJob[];
  total: number;
  page: number;
  page_size: number;
}

export interface BatchGenerateRequest {
  lines: string[];
  model_id: string;
  voice_id?: string;
  language?: string;
  speed?: number;
  output_format?: 'wav' | 'mp3' | 'ogg';
  extra?: Record<string, unknown>;
}

export interface BatchGenerateResponse {
  batch_id: string;
  job_ids: string[];
  total: number;
}

export interface BatchStatusResponse {
  batch_id: string;
  total: number;
  status_counts: Record<string, number>;
  jobs: TTSJob[];
}

export async function generateTTS(request: GenerateRequest): Promise<GenerateResponse> {
  const res = await http.post<GenerateResponse>('/tts/generate', request);
  return res.data;
}

export async function generateScript(request: ScriptRequest): Promise<GenerateResponse> {
  const res = await http.post<GenerateResponse>('/tts/script', request);
  return res.data;
}

async function postRecording(
  path: string,
  file: File,
  fields: Record<string, string | number>
): Promise<GenerateResponse> {
  const form = new FormData();
  form.append('file', file);
  for (const [key, value] of Object.entries(fields)) form.append(key, String(value));
  return (await http.post<GenerateResponse>(path, form, { timeout: 120_000 })).data;
}

export function convertVoice(file: File, modelId: string, voiceId: string) {
  return postRecording('/tts/convert', file, { model_id: modelId, voice_id: voiceId });
}

export function editSpeech(
  file: File,
  modelId: string,
  edit: { text: string; start: number; end: number; duration: number }
) {
  return postRecording('/tts/edit', file, { model_id: modelId, ...edit });
}

export async function getJob(jobId: string): Promise<TTSJob> {
  const res = await http.get<TTSJob>(`/tts/jobs/${jobId}`);
  return res.data;
}

export function getAudioUrl(jobId: string): string {
  return `/api/tts/jobs/${jobId}/audio`;
}

export async function cancelJob(jobId: string): Promise<void> {
  await http.delete(`/tts/jobs/${jobId}`);
}

export async function listJobs(params?: {
  page?: number;
  page_size?: number;
  model_id?: string;
  status?: JobStatus;
  search?: string;
}): Promise<JobListResponse> {
  const res = await http.get<JobListResponse>('/tts/jobs', { params });
  return res.data;
}

export async function batchGenerate(req: BatchGenerateRequest): Promise<BatchGenerateResponse> {
  const { data } = await http.post<BatchGenerateResponse>('/tts/batch', req);
  return data;
}

export async function getBatchStatus(batchId: string): Promise<BatchStatusResponse> {
  const { data } = await http.get<BatchStatusResponse>(`/tts/batches/${batchId}`);
  return data;
}

export function getBatchZipUrl(batchId: string): string {
  return `/api/tts/batches/${batchId}/zip`;
}

const MAX_POLL_FAILURES = 5;

/** Poll a job until it finishes; a few failed requests in a row are tolerated. */
export async function pollJob(
  jobId: string,
  onUpdate: (job: TTSJob) => void,
  intervalMs = 1000,
  timeoutMs = 1_800_000 // 30 min: Fish Speech can take 8+ min for long text
): Promise<TTSJob> {
  const start = Date.now();
  let failures = 0;
  while (Date.now() - start < timeoutMs) {
    let job: TTSJob | null = null;
    try {
      job = await getJob(jobId);
      failures = 0;
    } catch (err) {
      if (++failures >= MAX_POLL_FAILURES) throw err;
    }
    if (job) {
      onUpdate(job);
      if (isFinished(job.status)) return job;
    }
    await new Promise((r) => setTimeout(r, intervalMs));
  }
  throw new Error(`Job ${jobId} timed out`);
}

/** Removes finished jobs and their audio. */
export async function deleteJobs(ids: string[]): Promise<void> {
  for (let i = 0; i < ids.length; i += 100) {
    await http.post('/tts/jobs/delete', { ids: ids.slice(i, i + 100) });
  }
}

export function isFinished(status: JobStatus): boolean {
  return status === 'complete' || status === 'failed' || status === 'cancelled';
}
