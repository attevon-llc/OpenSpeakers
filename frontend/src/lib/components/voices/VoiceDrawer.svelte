<!-- One saved voice: listen, fix the transcript, test it, then use it. -->
<script lang="ts">
  import { errorText } from '$lib/api/client';
  import { getAudioUrl } from '$lib/api/tts';
  import {
    getVoice,
    getVoiceAudioUrl,
    transcribeVoice,
    updateVoice,
    type VoiceProfile,
    type VoiceProfileUpdate,
  } from '$lib/api/voices';
  import { Generation } from '$lib/generation.svelte';
  import { toast } from '$lib/stores/toast.svelte';
  import AudioPlayer from '../AudioPlayer.svelte';
  import GenerationStatus from '../GenerationStatus.svelte';
  import Modal from '../Modal.svelte';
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

  const test = () =>
    run.start({ model_id: voice.model_id, voice_id: voice.id, text: testText.trim() });
</script>

<Modal title={voice.name} side {onclose}>
  <div class="space-y-5">
    <button type="button" class="btn btn-primary w-full" onclick={onuse}>Use this voice</button>

    <audio controls preload="metadata" src={getVoiceAudioUrl(voice.id)} class="w-full"></audio>

    <form
      class="flex items-end gap-2"
      onsubmit={(e) => {
        e.preventDefault();
        void save({ name: name.trim() });
      }}
    >
      <label class="label mb-0 flex-1">
        Name
        <input class="input mt-1" bind:value={name} required maxlength="128" />
      </label>
      <button type="submit" class="btn" disabled={!name.trim() || name.trim() === voice.name}>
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
          disabled={!transcript.trim() || transcript === voice.reference_text}
          onclick={() => save({ reference_text: transcript.trim() })}
        >
          Save transcript
        </button>
        <button
          type="button"
          class="btn-sm btn-ghost"
          disabled={voice.reference_text_status === 'pending'}
          onclick={retranscribe}
        >
          Transcribe again
        </button>
      </div>
    </div>

    <div class="space-y-2 border-t border-line pt-4">
      <label class="label" for="test-text">Test this voice</label>
      <textarea id="test-text" class="input" rows="2" maxlength="500" bind:value={testText}
      ></textarea>
      <button type="button" class="btn" disabled={run.busy || !testText.trim()} onclick={test}>
        Generate test
      </button>
      <GenerationStatus {run} onretry={test} />
      {#if run.phase === 'complete' && run.job}
        <AudioPlayer src={getAudioUrl(run.job.id)} autoplay filename={voice.name} />
      {/if}
    </div>

    <button type="button" class="btn-sm btn-ghost text-danger-text" onclick={ondelete}>
      Delete voice
    </button>
  </div>
</Modal>
