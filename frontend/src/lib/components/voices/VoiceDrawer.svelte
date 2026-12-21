<!-- One saved voice: listen, fix the transcript, test it, then use it. -->
<script lang="ts">
  import { errorText } from '#lib/api/client.js';
  import { getAudioUrl } from '#lib/api/tts.js';
  import {
    getVoice,
    getVoiceAudioUrl,
    transcribeVoice,
    updateVoice,
    type VoiceProfile,
    type VoiceProfileUpdate,
  } from '#lib/api/voices.js';
  import { formatTime } from '#lib/format.js';
  import { Generation } from '#lib/generation.svelte.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import AudioPlayer from '../AudioPlayer.svelte';
  import GenerationStatus from '../GenerationStatus.svelte';
  import Modal from '../Modal.svelte';
  import ExtraClips from './ExtraClips.svelte';
  import TranscriptChip from './TranscriptChip.svelte';

  let {
    voice,
    onchange,
    onuse,
    ondelete,
    onclose,
  }: {
    voice: VoiceProfile;
    onchange: (voice: VoiceProfile) => void;
    onuse: () => void;
    ondelete: () => void;
    onclose: () => void;
  } = $props();

  let name = $derived(voice.name);
  let transcript = $derived(voice.reference_text ?? '');
  const renamed = $derived(!!name.trim() && name.trim() !== voice.name);
  const edited = $derived(!!transcript.trim() && transcript !== voice.reference_text);
  let testText = $state('Hello, this is a test of my cloned voice.');
  const run = new Generation();
  $effect(() => () => run.reset());

  // Automatic transcription finishes in the background.
  $effect(() => {
    if (voice.reference_text_status !== 'pending') return;
    const id = voice.id;
    const timer = setInterval(async () => {
      const fresh = await getVoice(id).catch(() => null);
      if (fresh && fresh.reference_text_status !== 'pending') onchange(fresh);
    }, 2000);
    const stop = setTimeout(() => clearInterval(timer), 120_000);
    return () => {
      clearInterval(timer);
      clearTimeout(stop);
    };
  });

  async function save(update: VoiceProfileUpdate) {
    try {
      onchange(await updateVoice(voice.id, update));
      toast.success('Saved');
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  async function retranscribe() {
    try {
      onchange(await transcribeVoice(voice.id));
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  let testButton = $state<HTMLButtonElement>();

  function test() {
    if (run.busy || !testText.trim()) return;
    void run.start({ model_id: voice.model_id, voice_id: voice.id, text: testText.trim() });
  }
</script>

<Modal title={voice.name} side {onclose}>
  <div class="space-y-5">
    <button type="button" class="btn btn-primary w-full" onclick={onuse}>Use this voice</button>

    <audio aria-label="Reference audio" controls preload="metadata" src={getVoiceAudioUrl(voice.id)} class="w-full"></audio>

    <form
      class="flex items-end gap-2"
      onsubmit={(e) => {
        e.preventDefault();
        if (renamed) void save({ name: name.trim() });
      }}
    >
      <label class="label mb-0 flex-1">
        Name
        <input class="input mt-1" bind:value={name} required maxlength="128" />
      </label>
      <button type="submit" class="btn" aria-disabled={!renamed}>
        Rename
      </button>
    </form>

    <div class="space-y-2">
      <div class="flex items-center justify-between">
        <label class="label mb-0" for="transcript">Transcript</label>
        <TranscriptChip status={voice.reference_text_status} />
      </div>
      <textarea id="transcript" class="input" rows="3" maxlength="4000" bind:value={transcript}
      ></textarea>
      <div class="flex gap-2">
        <button
          type="button"
          class="btn-sm"
          aria-disabled={!edited}
          onclick={() => edited && save({ reference_text: transcript.trim() })}
        >
          Save transcript
        </button>
        <button
          type="button"
          class="btn-sm btn-ghost"
          aria-disabled={voice.reference_text_status === 'pending'}
          onclick={() => voice.reference_text_status !== 'pending' && retranscribe()}
        >
          Transcribe again
        </button>
      </div>
      {#if voice.reference_segments?.length}
        <details>
          <summary class="cursor-pointer text-meta text-fg-2">Timestamps</summary>
          <ol class="mt-2 space-y-1 text-meta">
            {#each voice.reference_segments as segment (segment.start)}
              <li class="flex gap-2">
                <span class="shrink-0 text-fg-3 tabular-nums">
                  {formatTime(segment.start)} to {formatTime(segment.end)}
                </span>
                <span class="min-w-0 break-words">{segment.text}</span>
              </li>
            {/each}
          </ol>
        </details>
      {/if}
    </div>

    {#if modelStore.get(voice.model_id)?.capabilities.includes('multi_reference')}
      <ExtraClips {voice} {onchange} />
    {/if}

    <div class="space-y-2 border-t border-line pt-4">
      <label class="label" for="test-text">Test this voice</label>
      <textarea id="test-text" class="input" rows="2" maxlength="500" bind:value={testText}
      ></textarea>
      <button
        type="button"
        class="btn"
        bind:this={testButton}
        aria-disabled={run.busy || !testText.trim()}
        onclick={test}
      >
        Generate test
      </button>
      <GenerationStatus {run} onretry={test} oncancel={() => testButton?.focus()} />
      {#if run.phase === 'complete' && run.job}
        <AudioPlayer src={getAudioUrl(run.job.id)} autoplay />
      {/if}
    </div>

    <button type="button" class="btn-sm btn-ghost text-danger-text" onclick={ondelete}>
      Delete voice
    </button>
  </div>
</Modal>
