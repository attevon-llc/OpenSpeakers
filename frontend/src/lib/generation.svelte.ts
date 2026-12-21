/**
 * One generation from submit to audio. Polling the job is the source of truth; the
 * WebSocket only adds the loading/generating phase and streamed audio.
 */
import { errorText } from '$lib/api/client';
import {
  cancelJob,
  generateTTS,
  isFinished,
  pollJob,
  type GenerateRequest,
  type TTSJob,
} from '$lib/api/tts';
import { JobProgressSocket, type ProgressEvent } from '$lib/api/ws';
import { StreamPlayer } from '$lib/streamPlayer';

export type Phase = 'idle' | 'queued' | 'loading' | 'generating' | 'complete' | 'failed';

export function phaseFromEvent(event: ProgressEvent, current: Phase): Phase {
  if (event.type === 'audio_chunk') return 'generating';
  if (event.type !== 'progress') return current;
  if (event.step === 'model_loading') return event.percent === 100 ? 'generating' : 'loading';
  return event.step === 'generating' ? 'generating' : current;
}

class Superseded extends Error {}

export class Generation {
  phase = $state<Phase>('idle');
  job = $state<TTSJob | null>(null);
  error = $state('');
  elapsed = $state(0);
  streaming = $state(false);
  #jobId = '';
  #socket: JobProgressSocket | null = null;
  #player: StreamPlayer | null = null;
  #timer: ReturnType<typeof setInterval> | undefined;
  #run = 0;

  get busy(): boolean {
    return this.phase === 'queued' || this.phase === 'loading' || this.phase === 'generating';
  }

  async start(request: GenerateRequest, { stream = false } = {}): Promise<TTSJob | null> {
    this.reset();
    const run = this.#run;
    this.phase = 'queued';
    if (stream) this.#player = new StreamPlayer();
    const startedAt = Date.now();
    this.#timer = setInterval(() => (this.elapsed = (Date.now() - startedAt) / 1000), 250);
    try {
      const { job_id } = await generateTTS(request);
      if (run !== this.#run) return null;
      this.#jobId = job_id;
      this.#socket = new JobProgressSocket(job_id, (event) => this.#onEvent(event));
      this.#socket.connect();
      const job = await pollJob(job_id, (update) => {
        if (run !== this.#run) throw new Superseded();
        this.job = update;
      });
      this.phase =
        job.status === 'complete' ? 'complete' : job.status === 'failed' ? 'failed' : 'idle';
      this.error = job.error_message ?? '';
      this.#player?.flush();
      return job;
    } catch (err) {
      if (run !== this.#run || err instanceof Superseded) return null;
      this.phase = 'failed';
      this.error = errorText(err);
      return null;
    } finally {
      if (run === this.#run) this.#stopWatching();
    }
  }

  #onEvent(event: ProgressEvent): void {
    this.phase = phaseFromEvent(event, this.phase);
    if (event.type === 'audio_chunk' && event.chunk_data && this.#player) {
      this.streaming = true;
      this.#player.push(event.chunk_data, event.sample_rate ?? 24000);
    }
  }

  async cancel(): Promise<void> {
    const id = this.#jobId;
    if (this.job && isFinished(this.job.status)) return;
    this.reset();
    if (id) await cancelJob(id);
  }

  #stopWatching(): void {
    clearInterval(this.#timer);
    this.#socket?.disconnect();
    this.#socket = null;
  }

  /** Also detaches any running poll; call it when the page goes away. */
  reset(): void {
    this.#run++;
    this.#stopWatching();
    this.#player?.stop();
    this.#player = null;
    this.#jobId = '';
    this.phase = 'idle';
    this.job = null;
    this.error = '';
    this.elapsed = 0;
    this.streaming = false;
  }
}
