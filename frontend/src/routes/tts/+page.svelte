<script lang="ts">
  import { resolve } from '$app/paths';
  import { onMount, tick, untrack } from 'svelte';
  import { page } from '$app/state';
  import { errorText } from '#lib/api/client.js';
  import { getModelSettings } from '#lib/api/settings.js';
  import {
    getAudioUrl,
    getJob,
    listJobs,
    type GenerateRequest,
    type JobScript,
    type TTSJob,
  } from '#lib/api/tts.js';
  import {
    listBuiltinVoices,
    listVoices,
    type BuiltinVoice,
    type VoiceProfile,
  } from '#lib/api/voices.js';
  import { Generation } from '#lib/generation.svelte.js';
  import { buildExtra, defaultValues, type ParamValues, type VoiceKind } from '#lib/params.js';
  import { saveFormat, savedFormat, type Format } from '#lib/prefs.js';
  import { placementProblem } from '#lib/modelSettings.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { parseScript, scriptText } from '#lib/script.js';
  import { savedFor } from '#lib/voices.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import AudioPlayer from '#lib/components/AudioPlayer.svelte';
  import GenerationStatus from '#lib/components/GenerationStatus.svelte';
  import JobCard from '#lib/components/jobs/JobCard.svelte';
  import ModelSelect from '#lib/components/ModelSelect.svelte';
  import { offlineNote } from '#lib/models.js';
  import ModelState from '#lib/components/ModelState.svelte';
  import ParamFields from '#lib/components/ParamFields.svelte';
  import ScriptEditor, { toLine, type Line } from '#lib/components/ScriptEditor.svelte';
  import SaveVoice from '#lib/components/SaveVoice.svelte';
  import TagChips from '#lib/components/TagChips.svelte';
  import VoiceHint from '#lib/components/VoiceHint.svelte';
  import VoiceSelect from '#lib/components/VoiceSelect.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import VoiceMatch from '#lib/components/VoiceMatch.svelte';

  const MODEL_KEY = 'openspeakers:selected_model';
  const MODE_KEY = 'openspeakers:speech_mode';
  const MAX_CHARS = 4096; // Short mode; a script's limit comes from the server.

  let modelId = $state('');
  let voiceId = $state('');
  let text = $state('');
  let language = $state('en');
  let speed = $state(1);
  let pitch = $state(0);
  let format = $state<Format>(savedFormat());
  let seed = $state('');
  let values = $state<ParamValues>({});
  let mode = $state<'short' | 'script'>('short');
  let speakers = $state(['', '']);
  let lines = $state<Line[]>([toLine({ speaker: 0, text: '' }), toLine({ speaker: 1, text: '' })]);
  let builtin = $state<BuiltinVoice[]>([]);
  let voices = $state<VoiceProfile[]>([]);
  let recent = $state<TTSJob[]>([]);
  let textarea = $state<HTMLTextAreaElement>();
  let ready = $state(false);

  const run = new Generation();
  $effect(() => () => run.reset());

  const model = $derived(modelStore.get(modelId));
  const saved = $derived(savedFor(voices, model));
  const script = $derived(mode === 'script');
  const length = $derived(script ? scriptText(lines).length : text.length);
  const maxChars = $derived(script ? (model?.maxTextChars ?? 0) : MAX_CHARS);
  const offline = $derived(offlineNote(model));
  const canGenerate = $derived(
    !!model &&
      !offline &&
      length > 0 &&
      (script || !!text.trim()) &&
      length <= maxChars &&
      !run.busy
  );
  let generateButton = $state<HTMLButtonElement>();
  const job = $derived(run.phase === 'complete' ? run.job : null);

  const kinds = $derived.by<VoiceKind[]>(() => {
    const chosen = script ? speakers : [voiceId];
    const cloned = (voice: string) => saved.some((v) => v.id === voice);
    return [...new Set(chosen.map((v): VoiceKind => (cloned(v) ? 'clone' : 'preset')))];
  });

  /** Why the chosen model cannot go on its card, as the backend judges it. */
  let fitProblem = $state<string | null>(null);
  const chosenId = $derived(model?.id); // the model list is re-read on a timer
  $effect(() => {
    const id = chosenId;
    fitProblem = null;
    if (!id) return;
    let stale = false;
    getModelSettings(id).then(
      (settings) => {
        if (!stale) fitProblem = placementProblem(settings);
      },
      () => {} // only a hint: a failed job still says why
    );
    return () => {
      stale = true;
    };
  });

  $effect(() => saveFormat(format));

  onMount(() => {
    if (localStorage.getItem(MODE_KEY) === 'script') mode = 'script';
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
        const stored = old.parameters?.script as JobScript | undefined;
        mode = stored ? 'script' : 'short';
        if (stored) {
          speakers = stored.speakers.map((v) => v ?? '');
          lines = stored.turns.map(([speaker, line]) => toLine({ speaker, text: line }));
        } else {
          text = old.text;
        }
        choose(old.model_id, old.voice_profile_id ?? old.voice_id ?? '', !!stored);
      } catch (err) {
        toast.error(errorText(err));
      }
    }
    ready = true;
    await loadRecent();
  }

  /** Voices and parameters belong to a model, so they change together. */
  function choose(id: string, voice = '', keepSpeakers = false) {
    modelId = id;
    voiceId = voice;
    values = defaultValues(modelStore.get(id)?.params ?? []);
    builtin = [];
    voices = [];
    const next = modelStore.get(id);
    if (!next) return;
    localStorage.setItem(MODEL_KEY, id);
    if (next.languages.length && !next.languages.includes(language)) language = next.languages[0];
    void loadVoices(id, keepSpeakers);
  }

  async function loadVoices(id: string, keepSpeakers: boolean) {
    const [presets, profiles] = await Promise.all([
      listBuiltinVoices(id).catch(() => []),
      listVoices()
        .then((r) => r.voices)
        .catch(() => []),
    ]);
    if (id !== modelId) return;
    builtin = presets;
    voices = profiles;
    if (voiceId && ![...saved, ...builtin].some((v) => v.id === voiceId)) voiceId = '';
    if (!keepSpeakers) assignVoices();
  }

  /** Keeps each speaker's voice if this model has it, else gives each another preset. */
  function assignVoices() {
    const known = new Set([...saved, ...builtin].map((v) => v.id));
    speakers = speakers.map((voice, i) =>
      known.has(voice) ? voice : (builtin[i % builtin.length]?.id ?? '')
    );
  }

  /** Text already typed becomes the first turns, so switching loses nothing. */
  function setMode(next: 'short' | 'script') {
    mode = next;
    localStorage.setItem(MODE_KEY, next);
    if (next !== 'script' || !text.trim() || scriptText(lines)) return;
    try {
      const parsed = parseScript(text, model?.maxSpeakers ?? 4);
      while (speakers.length < parsed.speakers) speakers.push('');
      lines = parsed.turns.map(toLine);
      assignVoices();
    } catch {
      lines = [toLine({ speaker: 0, text: text.trim() })];
    }
  }

  async function loadRecent() {
    recent = await listJobs({ page_size: 6 })
      .then((r) => r.jobs)
      .catch(() => []);
  }

  async function generate() {
    if (!canGenerate || !model) return;
    const settings: Omit<GenerateRequest, 'text' | 'voice_id'> = {
      model_id: model.id,
      language,
      speed,
      pitch,
      output_format: format,
      extra: buildExtra(model.params, values, model.seed ? seed : '', kinds),
    };
    const done = await run.start(
      script
        ? {
            ...settings,
            speakers: speakers.map((voice) => ({ voice_id: voice || null })),
            turns: lines
              .filter((l) => l.text.trim())
              .map((l) => ({ speaker: l.speaker, text: l.text })),
          }
        : { ...settings, text: text.trim(), voice_id: voiceId || null },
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
      <a href={resolve('/clone')} class="btn">Clone a voice</a>
    {/snippet}
  </PageHeader>

  {#if modelStore.error}
    <div class="mb-4">
      <ErrorState message={modelStore.error} onretry={() => modelStore.refresh()} />
    </div>
  {/if}

  <div class="mb-4 flex flex-wrap items-center gap-2">
    <div class="flex gap-1" role="group" aria-label="Mode">
      <button
        type="button"
        class="btn"
        aria-pressed={!script}
        disabled={run.busy}
        onclick={() => setMode('short')}
      >
        Short
      </button>
      <button
        type="button"
        class="btn"
        aria-pressed={script}
        disabled={run.busy}
        onclick={() => setMode('script')}
      >
        Script
      </button>
    </div>
    <p class="text-meta text-fg-2">
      {script
        ? 'Long text and several speakers, joined into one audio file.'
        : 'One voice, one short piece of text.'}
    </p>
  </div>

  <div class="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
    <div class="space-y-4">
      <section class="surface space-y-2 p-4">
        {#if script}
          <ScriptEditor
            bind:speakers
            bind:lines
            {builtin}
            {saved}
            {modelId}
            maxSpeakers={model?.maxSpeakers ?? 4}
            note={model?.speakerNote}
            tags={model?.tags}
            tagHint={model?.tagHint}
            disabled={run.busy}
          />
        {:else}
          <label class="label mb-0" for="tts-text">Text</label>
          <textarea
            id="tts-text"
            class="input"
            rows="7"
            maxlength={MAX_CHARS}
            placeholder="What should be said?"
            bind:this={textarea}
            bind:value={text}></textarea>
          <TagChips tags={model?.tags ?? []} hint={model?.tagHint} oninsert={insert} />
        {/if}
        <div class="flex items-center justify-between gap-2">
          <span
            class="text-caption tabular-nums {length > maxChars && model
              ? 'text-danger-text'
              : 'text-fg-3'}"
          >
            {length} / {maxChars} characters
          </span>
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
        {#if offline}
          <p class="text-meta text-danger-text" role="alert">{offline}</p>
        {/if}
      </section>

      {#if run.phase !== 'idle'}
        <section class="surface space-y-3 p-4" aria-label="Result">
          <GenerationStatus {run} onretry={generate} oncancel={() => generateButton?.focus()} />
          {#if job}
            <AudioPlayer src={getAudioUrl(job.id)} autoplay={!run.streaming} />
            {#if job.processing_time_ms}
              <p class="text-meta text-fg-3">
                Generated in {(job.processing_time_ms / 1000).toFixed(1)} s
              </p>
            {/if}
            {#if model?.capabilities.includes('voice_design') && !job.parameters?.script}
              <SaveVoice jobId={job.id} />
            {/if}
            {#if job.voice_profile_id}
              <VoiceMatch
                voiceId={job.voice_profile_id}
                score={job.speaker_similarity}
                generated={getAudioUrl(job.id)}
                modelId={job.model_id}
              />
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
          bind:value={() => modelId, (id) => choose(id, voiceId)}
          disabled={run.busy}
        />
        {#if model}
          <ModelState {model} />
          <p class="text-meta text-fg-2">{model.help || model.description}</p>
          {#if fitProblem}
            <p class="text-meta text-danger-text">{fitProblem}</p>
          {/if}
        {/if}

        {#if !script}
          <label class="label mb-0" for="voice">Voice</label>
          <VoiceSelect
            id="voice"
            bind:value={voiceId}
            {builtin}
            {saved}
            {modelId}
            disabled={run.busy}
          />
          <VoiceHint voice={voiceId} {builtin} {saved} {modelId} />
        {/if}
        {#if model && !model.cloning && voices.length}
          <p class="text-meta text-fg-2">
            {model.name} speaks only its built-in voices. Pick a cloning model to use a saved voice.
          </p>
        {:else if model?.cloning && !voices.length}
          <p class="text-meta text-fg-2">
            No saved voice yet. <a class="underline" href={resolve('/clone')}>Clone one</a>.
          </p>
        {/if}
      </section>

      {#if model}
        <details class="surface p-4">
          <summary class="cursor-pointer text-body font-medium">Advanced settings</summary>
          <div class="mt-3">
            <ParamFields
              {model}
              {builtin}
              {kinds}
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
        <a href={resolve('/history')} class="text-meta text-accent-text hover:underline">
          All history
        </a>
      </div>
      <div class="card-grid">
        {#each recent as item (item.id)}
          <JobCard job={item} modelName={modelStore.get(item.model_id)?.name ?? item.model_id} />
        {/each}
      </div>
    </section>
  {/if}
</PageShell>
