<script lang="ts">
  import { resolve } from '$app/paths';
  import { onMount } from 'svelte';
  import { errorText } from '#lib/api/client.js';
  import { convertVoice, editSpeech, getAudioUrl } from '#lib/api/tts.js';
  import { transcribeFile } from '#lib/api/transcriptions.js';
  import { listVoices, type VoiceProfile } from '#lib/api/voices.js';
  import { Generation } from '#lib/generation.svelte.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import { clock, replaceWords, type Word } from '#lib/transcript.js';
  import AudioPlayer from '#lib/components/AudioPlayer.svelte';
  import GenerationStatus from '#lib/components/GenerationStatus.svelte';
  import ModelSelect from '#lib/components/ModelSelect.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import AudioInput from '#lib/components/voices/AudioInput.svelte';

  let mode = $state<'convert' | 'edit'>('convert');
  let file = $state<File | null>(null);
  let chosen = $state('');
  let voiceId = $state('');
  let saved = $state<VoiceProfile[]>([]);
  let words = $state<Word[]>([]);
  let picked = $state<number[]>([]);
  let replacement = $state('');
  let transcribing = $state(false);

  const run = new Generation();
  $effect(() => () => run.reset());

  const capability = $derived(mode === 'convert' ? 'voice_conversion' : 'speech_editing');
  const models = $derived(modelStore.list.filter((m) => m.capabilities.includes(capability)));
  const model = $derived(models.find((m) => m.id === chosen) ?? models[0]);
  const span = $derived(picked.length ? picked : null);
  const ready = $derived(
    !!file &&
      !!model &&
      !run.busy &&
      (mode === 'convert' ? !!voiceId : !!span && !!replacement.trim())
  );

  // Another recording has other words.
  $effect(() => {
    void file;
    words = [];
    picked = [];
  });

  onMount(async () => {
    await modelStore.refresh();
    saved = await listVoices()
      .then((r) => r.voices)
      .catch(() => []);
  });

  async function findWords() {
    if (!file || transcribing) return;
    const from = file;
    transcribing = true;
    try {
      const result = await transcribeFile(from);
      if (from !== file) return;
      words = result.words;
      picked = [];
      if (!words.length) toast.info('No speech was found in this audio.');
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      transcribing = false;
    }
  }

  /** The first click marks a word; a second marks the other end; a third starts over. */
  function pick(index: number) {
    picked = picked.length === 1 ? [picked[0], index] : [index];
  }

  const marked = (index: number) =>
    !!span && index >= Math.min(...span) && index <= Math.max(...span);

  async function generate() {
    if (!ready || !file || !model) return;
    const recording = file;
    const submit =
      mode === 'convert'
        ? () => convertVoice(recording, model.id, voiceId)
        : () => {
            const edit = replaceWords(words, span![0], span![span!.length - 1], replacement);
            return editSpeech(recording, model.id, edit);
          };
    await run.start({ submit });
  }
</script>

<PageShell title="Change voice">
  <PageHeader
    title="Change voice"
    description="Say a recording in a saved voice, or replace some of its words."
  />

  <div class="mb-4 flex gap-1" role="group" aria-label="Mode">
    <button
      type="button"
      class="btn"
      aria-pressed={mode === 'convert'}
      disabled={run.busy}
      onclick={() => (mode = 'convert')}
    >
      Convert voice
    </button>
    <button
      type="button"
      class="btn"
      aria-pressed={mode === 'edit'}
      disabled={run.busy}
      onclick={() => (mode = 'edit')}
    >
      Edit words
    </button>
  </div>

  <section class="surface space-y-3 p-4">
    <AudioInput bind:file />
    <p class="text-meta text-fg-2">At most 30 seconds.</p>

    {#if mode === 'edit'}
      <button type="button" class="btn" aria-disabled={!file || transcribing} onclick={findWords}>
        {transcribing ? 'Finding the words' : 'Find the words'}
      </button>
      {#if words.length}
        <fieldset>
          <legend class="label">Select the first and last word to replace</legend>
          <div class="flex flex-wrap gap-1">
            {#each words as word, i (i)}
              <button
                type="button"
                class="btn-sm"
                aria-pressed={marked(i)}
                title={clock(word.start)}
                onclick={() => pick(i)}
              >
                {word.word.trim()}
              </button>
            {/each}
          </div>
        </fieldset>
        <label class="label" for="replacement">New words</label>
        <input id="replacement" class="input" maxlength="500" bind:value={replacement} />
      {/if}
    {/if}

    <div class="grid gap-3 sm:grid-cols-2">
      <div>
        <label class="label" for="model">Model</label>
        <ModelSelect {models} bind:value={() => model?.id ?? '', (id) => (chosen = id)} />
      </div>
      {#if mode === 'convert'}
        <div>
          <label class="label" for="voice">Voice</label>
          <select id="voice" class="select" bind:value={voiceId}>
            <option value="">Choose a saved voice</option>
            {#each saved as v (v.id)}
              <option value={v.id} disabled={!!v.unfit[model?.id ?? '']}>
                {v.name}{v.unfit[model?.id ?? ''] ? ` (${v.unfit[model?.id ?? '']})` : ''}
              </option>
            {/each}
          </select>
        </div>
      {/if}
    </div>
    {#if mode === 'convert' && !saved.length}
      <p class="text-meta text-fg-2">
        No saved voice yet. <a class="underline" href={resolve('/clone')}>Clone one</a>.
      </p>
    {/if}
    <button type="button" class="btn btn-primary" aria-disabled={!ready} onclick={generate}>
      {mode === 'convert' ? 'Convert' : 'Replace words'}
    </button>
  </section>

  {#if run.phase !== 'idle'}
    <section class="surface mt-4 space-y-3 p-4" aria-label="Result">
      <GenerationStatus {run} onretry={generate} />
      {#if run.phase === 'complete' && run.job}
        <AudioPlayer src={getAudioUrl(run.job.id)} autoplay />
      {/if}
    </section>
  {/if}
</PageShell>
