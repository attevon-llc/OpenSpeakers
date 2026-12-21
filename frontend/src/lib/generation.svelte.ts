/**
 * One generation from submit to audio. Polling the job is the source of truth; the
 * WebSocket only adds the loading/generating phase and streamed audio.
 */
import { errorText } from '#lib/api/client.js';
import {
  cancelJob,
  generateScript,
  generateTTS,
  isFinished,
  pollJob,
  type GenerateRequest,
  type GenerateResponse,
  type ScriptRequest,
  type TTSJob,
} from '#lib/api/tts.js';
import { JobProgressSocket, type ProgressEvent } from '#lib/api/ws.js';
import { StreamPlayer } from '#lib/streamPlayer.js';

export type Phase = 'idle' | 'queued' | 'loading' | 'generating' | 'complete' | 'failed';

export function phaseFromEvent(event: ProgressEvent, current: Phase): Phase {
  if (event.type === 'audio_chunk') return 'generating';
  if (event.type !== 'progress') return current;
  if (event.step === 'model_loading') return event.percent === 100 ? 'generating' : 'loading';
  return event.step === 'generating' ? 'generating' : current;
}

/** A job submitted some other way, such as with an uploaded file. */
interface Submission {
  submit: () => Promise<GenerateResponse>;
}

class Superseded extends Error {}

const delay = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

export class Generation {
  phase = $state<Phase>('idle');
  job = $state<TTSJob | null>(null);
  error = $state('');
  /** "Part 3 of 12" for jobs generated in parts. */
  part = $state('');
  elapsed = $state(0);
  streaming = $state(false);
  paused = $state(false);
  #jobId = '';
  #socket: JobProgressSocket | null = null;
  #player: StreamPlayer | null = null;
  #timer: ReturnType<typeof setInterval> | undefined;
  #run = 0;
  /** A run the user cancelled before the server had named its job. */
  #cancelledRun = -1;

  get busy(): boolean {
    return this.phase === 'queued' || this.phase === 'loading' || this.phase === 'generating';
  }

  async start(
    request: GenerateRequest | ScriptRequest | Submission,
    { stream = false } = {}
  ): Promise<TTSJob | null> {
    this.reset();
    const run = this.#run;
    this.phase = 'queued';
    if (stream) this.#player = new StreamPlayer();
    const startedAt = Date.now();
    this.#timer = setInterval(() => (this.elapsed = (Date.now() - startedAt) / 1000), 250);
    try {
      const { job_id } =
        'submit' in request
          ? await request.submit()
          : 'turns' in request
            ? await generateScript(request)
            : await generateTTS(request);
      if (run !== this.#run) {
        if (this.#cancelledRun === run) await cancelJob(job_id).catch(() => {});
        return null;
      }
      this.#jobId = job_id;
      this.#socket = new JobProgressSocket(job_id, (event) => this.#onEvent(event));
      this.#socket.connect();
      const job = await pollJob(
        job_id,
        (update) => {
          if (run !== this.#run) throw new Superseded();
          this.job = update;
        },
        1000,
        // A long script can take hours on a slow model.
        'turns' in request ? 3 * 3_600_000 : undefined
      );
      // The last audio chunks can trail the poll that saw the job finish.
      if (this.streaming) await Promise.race([this.#socket?.done, delay(2000)]);
      if (run !== this.#run) return null;
      this.phase =
        job.status === 'complete' ? 'complete' : job.status === 'failed' ? 'failed' : 'idle';
      this.error = job.error_message ?? '';
      this.#player?.finish();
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
    if (event.type === 'progress' && event.detail?.startsWith('Part ')) this.part = event.detail;
    if (event.type === 'audio_chunk' && event.chunk_data && this.#player) {
      this.streaming = true;
      this.#player.push(event.chunk_data, event.sample_rate ?? 24000);
    }
  }

  /** Pauses or resumes audio that is playing as it arrives. */
  togglePause(): void {
    if (this.#player) this.paused = this.#player.togglePause();
  }

  async cancel(): Promise<void> {
    const id = this.#jobId;
    if (this.job && isFinished(this.job.status)) return;
    this.#cancelledRun = this.#run;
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
    this.part = '';
    this.elapsed = 0;
    this.streaming = false;
    this.paused = false;
  }
}
