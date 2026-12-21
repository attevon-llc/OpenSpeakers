<script lang="ts">
  import { onMount, tick, untrack } from 'svelte';
  import { page } from '$app/state';
  import { errorText } from '#lib/api/client.js';
  import { getAudioUrl, getJob, listJobs, type TTSJob } from '#lib/api/tts.js';
  import {
    listBuiltinVoices,
    listVoices,
    type BuiltinVoice,
    type VoiceProfile,
  } from '#lib/api/voices.js';
  import { Generation } from '#lib/generation.svelte.js';
  import { buildExtra, defaultValues, MODEL_TAGS, type ParamValues } from '#lib/params.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import AudioPlayer from '#lib/components/AudioPlayer.svelte';
  import DialogueEditor from '#lib/components/DialogueEditor.svelte';
  import GenerationStatus from '#lib/components/GenerationStatus.svelte';
  import JobCard from '#lib/components/jobs/JobCard.svelte';
  import ModelSelect from '#lib/components/ModelSelect.svelte';
  import ModelState from '#lib/components/ModelState.svelte';
  import ParamFields from '#lib/components/ParamFields.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import VoiceMatch from '#lib/components/VoiceMatch.svelte';

  const MODEL_KEY = 'openspeakers:selected_model';
  const MAX_CHARS = 4096;

  let modelId = $state('');
  let voiceId = $state('');
  let text = $state('');
  let language = $state('en');
  let speed = $state(1);
  let pitch = $state(0);
  let format = $state<'wav' | 'mp3' | 'ogg'>('wav');
  let seed = $state('');
  let values = $state<ParamValues>({});
  let dialogue = $state(false);
  let builtin = $state<BuiltinVoice[]>([]);
  let saved = $state<VoiceProfile[]>([]);
  let recent = $state<TTSJob[]>([]);
  let textarea = $state<HTMLTextAreaElement>();
  let ready = $state(false);

  const run = new Generation();
  $effect(() => () => run.reset());

  const model = $derived(modelStore.get(modelId));
  const canGenerate = $derived(
    !!model && !!text.trim() && text.length <= MAX_CHARS && !run.busy
  );
  let generateButton = $state<HTMLButtonElement>();
  const job = $derived(run.phase === 'complete' ? run.job : null);

  onMount(() => {
    void start();
  });

  // Runs when the model list first arrives, even if the server was down at first.
  $effect(() => {
    if (ready && !modelId && modelStore.list.length) untrack(chooseDefault);
  });

  function chooseDefault() {
    const query = page.url.searchParams;
    const ids = modelStore.list.map((m) => m.id);
    const wanted = [
      query.get('model'),
      localStorage.getItem(MODEL_KEY),
      modelStore.active[0]?.id,
      'kokoro',
    ].find((id) => id && ids.includes(id));
    choose(wanted ?? ids[0], query.get('voice') ?? '');
  }

  async function start() {
    const query = page.url.searchParams;
    const reuse = query.get('job');
    await modelStore.refresh();
    if (reuse) {
      try {
        const old = await getJob(reuse);
        text = old.text;
        choose(old.model_id, old.voice_profile_id ?? old.voice_id ?? '');
      } catch (err) {
        toast.error(errorText(err));
      }
    }
    ready = true;
    await loadRecent();
  }

  /** Voices and parameters belong to a model, so they change together. */
  function choose(id: string, voice = '') {
    modelId = id;
    voiceId = voice;
    values = defaultValues(id);
    builtin = [];
    saved = [];
    const next = modelStore.get(id);
    if (!next) return;
    localStorage.setItem(MODEL_KEY, id);
    if (!next.dialogue) dialogue = false;
    if (next.languages.length && !next.languages.includes(language)) language = next.languages[0];
    void loadVoices(id);
  }

  async function loadVoices(id: string) {
    const [presets, profiles] = await Promise.all([
      listBuiltinVoices(id).catch(() => []),
      listVoices(id)
        .then((r) => r.voices)
        .catch(() => []),
    ]);
    if (id !== modelId) return;
    builtin = presets;
    saved = profiles;
  }

  async function loadRecent() {
    recent = await listJobs({ page_size: 6 })
      .then((r) => r.jobs)
      .catch(() => []);
  }

  async function generate() {
    if (!canGenerate || !model) return;
    const done = await run.start(
      {
        model_id: model.id,
        text: text.trim(),
        voice_id: voiceId || null,
        language,
        speed,
        pitch,
        output_format: format,
        extra: buildExtra(values, seed),
      },
      { stream: model.streaming }
    );
    if (done) await Promise.all([loadRecent(), modelStore.refresh()]);
  }

  async function insert(tag: string) {
    const at = textarea?.selectionStart ?? text.length;
    text = text.slice(0, at) + tag + text.slice(textarea?.selectionEnd ?? at);
    await tick();
    textarea?.focus();
    textarea?.setSelectionRange(at + tag.length, at + tag.length);
  }
</script>

<svelte:window
  onkeydown={(e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') void generate();
  }}
/>

<PageShell title="Speech">
  <PageHeader title="Speech" description="Type text, pick a model and a voice, and generate audio.">
    {#snippet actions()}
      <a href="/clone" class="btn">Clone a voice</a>
    {/snippet}
  </PageHeader>

  {#if modelStore.error}
    <div class="mb-4">
      <ErrorState message={modelStore.error} onretry={() => modelStore.refresh()} />
    </div>
  {/if}

  <div class="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
    <div class="space-y-4">
      <section class="surface space-y-2 p-4">
        <div class="flex items-center justify-between gap-2">
          <label class="label mb-0" for="tts-text">Text</label>
          {#if model?.dialogue}
            <label class="flex items-center gap-2 text-meta text-fg-2">
              <input type="checkbox" bind:checked={dialogue} /> Dialogue mode
            </label>
          {/if}
        </div>
        {#if dialogue && model?.dialogue}
          <DialogueEditor format={model.dialogueFormat} bind:value={text} disabled={run.busy} />
        {:else}
          <textarea
            id="tts-text"
            class="input"
            rows="7"
            maxlength={MAX_CHARS}
            placeholder="What should be said?"
            bind:this={textarea}
            bind:value={text}></textarea>
          {#if MODEL_TAGS[modelId]}
            <div class="flex flex-wrap gap-1">
              {#each MODEL_TAGS[modelId] as tag (tag)}
                <button type="button" class="chip" onclick={() => insert(tag)}>{tag}</button>
              {/each}
            </div>
          {/if}
        {/if}
        <div class="flex items-center justify-between gap-2">
          <span class="text-caption text-fg-3 tabular-nums">{text.length} / {MAX_CHARS}</span>
          <button
            type="button"
            class="btn btn-primary"
            bind:this={generateButton}
            aria-disabled={!canGenerate}
            title="Ctrl+Enter"
            onclick={generate}
          >
            Generate speech
          </button>
        </div>
      </section>

      {#if run.phase !== 'idle'}
        <section class="surface space-y-3 p-4" aria-label="Result">
          <GenerationStatus
            {run}
            onretry={generate}
            oncancel={() => generateButton?.focus()}
          />
          {#if job}
            <AudioPlayer src={getAudioUrl(job.id)} autoplay={!run.streaming} />
            {#if job.processing_time_ms}
              <p class="text-meta text-fg-3">
                Generated in {(job.processing_time_ms / 1000).toFixed(1)} s
              </p>
            {/if}
            {#if job.voice_profile_id}
              <VoiceMatch voiceId={job.voice_profile_id} score={job.speaker_similarity} />
            {/if}
          {/if}
        </section>
      {/if}
    </div>

    <div class="space-y-4">
      <section class="surface space-y-3 p-4">
        <label class="label mb-0" for="model">Model</label>
        <ModelSelect
          models={modelStore.list}
          bind:value={() => modelId, (id) => choose(id)}
          disabled={run.busy}
        />
        {#if model}
          <ModelState {model} />
          <p class="text-meta text-fg-2">{model.help || model.description}</p>
        {/if}

        <label class="label mb-0" for="voice">Voice</label>
        <select id="voice" class="select" bind:value={voiceId} disabled={run.busy}>
          <option value="">Default voice</option>
          {#if saved.length}
            <optgroup label="My voices">
              {#each saved as v (v.id)}
                <option value={v.id}>{v.name}</option>
              {/each}
            </optgroup>
          {/if}
          {#if builtin.length}
            <optgroup label="Built-in voices">
              {#each builtin as v (v.id)}
                <option value={v.id}>{v.name}</option>
              {/each}
            </optgroup>
          {/if}
        </select>
        {#if model?.cloning && !saved.length}
          <p class="text-meta text-fg-2">
            No saved voice for this model yet. <a class="underline" href="/clone">Clone one</a>.
          </p>
        {/if}
      </section>

      {#if model}
        <details class="surface p-4">
          <summary class="cursor-pointer text-body font-medium">Advanced settings</summary>
          <div class="mt-3">
            <ParamFields
              {model}
              bind:values
              bind:language
              bind:speed
              bind:pitch
              bind:format
              bind:seed
            />
          </div>
        </details>
      {/if}
    </div>
  </div>

  {#if recent.length}
    <section class="mt-6">
      <div class="mb-2 flex items-center justify-between">
        <h2 class="text-title font-semibold">Recent</h2>
        <a href="/history" class="text-meta text-accent-text hover:underline">All history</a>
      </div>
      <div class="card-grid">
        {#each recent as item (item.id)}
          <JobCard job={item} modelName={modelStore.get(item.model_id)?.name ?? item.model_id} />
        {/each}
      </div>
    </section>
  {/if}
</PageShell>
