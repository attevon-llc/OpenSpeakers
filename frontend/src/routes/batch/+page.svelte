<script lang="ts">
  import { untrack } from 'svelte';
  import { announce } from '#lib/announce.svelte.js';
  import { errorText } from '#lib/api/client.js';
  import {
    batchGenerate,
    getBatchStatus,
    getBatchZipUrl,
    isFinished,
    type TTSJob,
  } from '#lib/api/tts.js';
  import {
    listBuiltinVoices,
    listVoices,
    type BuiltinVoice,
    type VoiceProfile,
  } from '#lib/api/voices.js';
  import { buildExtra, defaultValues, type ParamValues, type VoiceKind } from '#lib/params.js';
  import { saveFormat, savedFormat, type Format } from '#lib/prefs.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { savedFor } from '#lib/voices.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import JobCard from '#lib/components/jobs/JobCard.svelte';
  import ModelSelect from '#lib/components/ModelSelect.svelte';
  import ParamFields from '#lib/components/ParamFields.svelte';
  import VoiceHint from '#lib/components/VoiceHint.svelte';
  import VoiceSelect from '#lib/components/VoiceSelect.svelte';
  import Icon from '#lib/components/ui/Icon.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';

  const MAX_LINES = 100;

  let script = $state('');
  let modelId = $state('');
  let voiceId = $state('');
  let format = $state<Format>(savedFormat());
  let language = $state('en');
  let speed = $state(1);
  let pitch = $state(0); // no registered model takes pitch; ParamFields binds it
  let seed = $state('');
  let values = $state<ParamValues>({});
  let builtin = $state<BuiltinVoice[]>([]);
  let voices = $state<VoiceProfile[]>([]);
  let batchId = $state('');
  let jobs = $state<TTSJob[]>([]);
  let submitting = $state(false);

  const lines = $derived(
    script
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean)
  );
  const finished = $derived(jobs.filter((j) => isFinished(j.status)).length);
  const running = $derived(submitting || (!!batchId && (!jobs.length || finished < jobs.length)));

  $effect(() => {
    if (!modelId && modelStore.list.length) modelId = modelStore.list[0].id;
  });

  // The id alone, so that a status poll does not reset the settings.
  const model = $derived(modelStore.get(modelId));
  const saved = $derived(savedFor(voices, model));
  const kinds = $derived<VoiceKind[]>([saved.some((v) => v.id === voiceId) ? 'clone' : 'preset']);

  $effect(() => {
    const id = modelId;
    builtin = [];
    if (!id) return;
    untrack(() => {
      const next = modelStore.get(id);
      values = defaultValues(next?.params ?? []);
      if (next && !next.languages.includes(language)) language = next.languages[0] ?? 'en';
    });
    void Promise.all([
      listVoices()
        .then((r) => r.voices)
        .catch(() => []),
      listBuiltinVoices(id).catch(() => []),
    ]).then(([profiles, presets]) => {
      if (id !== modelId) return;
      voices = profiles;
      builtin = presets;
      // A saved voice stays chosen across models; another model's built-in voice does not.
      if (voiceId && ![...saved, ...builtin].some((v) => v.id === voiceId)) voiceId = '';
    });
  });

  $effect(() => saveFormat(format));

  $effect(() => {
    const id = batchId;
    if (!id || !running) return;
    const timer = setInterval(async () => {
      // A failed poll is retried on the next tick.
      const status = await getBatchStatus(id).catch(() => null);
      if (status && id === batchId) jobs = status.jobs;
    }, 2000);
    return () => clearInterval(timer);
  });

  const blocked = $derived(running || !modelId || !lines.length || lines.length > MAX_LINES);

  // Spoken once per batch: the counter itself changes too often.
  $effect(() => {
    if (batchId && jobs.length && finished === jobs.length) announce('Batch finished');
  });

  async function upload(input: HTMLInputElement) {
    const file = input.files?.[0];
    if (file) script = await file.text();
    // Lets the same file be chosen again.
    input.value = '';
  }

  async function submit() {
    if (blocked) return;
    submitting = true;
    jobs = [];
    batchId = '';
    try {
      const res = await batchGenerate({
        lines,
        model_id: modelId,
        voice_id: voiceId || undefined,
        language,
        speed,
        output_format: format,
        extra: model ? buildExtra(model.params, values, model.seed ? seed : '', kinds) : {},
      });
      batchId = res.batch_id;
      announce(`${res.total} lines queued`);
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      submitting = false;
    }
  }
</script>

<PageShell title="Batch">
  <PageHeader title="Batch" description="Generate many clips at once, one per line." />

  <section class="surface space-y-3 p-4">
    <textarea
      class="input"
      rows="8"
      aria-label="Lines"
      placeholder="One clip per line"
      bind:value={script}></textarea>
    <div class="flex flex-wrap items-center gap-2 text-meta text-fg-3">
      <span class="tabular-nums {lines.length > MAX_LINES ? 'text-danger-text' : ''}">
        {lines.length} / {MAX_LINES} lines
      </span>
      <label class="btn-sm file-target">
        <Icon name="upload" size={14} /> Load a .txt file
        <input
          type="file"
          accept=".txt,text/plain"
          class="sr-only"
          onchange={(e) => upload(e.currentTarget)}
        />
      </label>
    </div>
    <div class="grid gap-3 sm:grid-cols-2">
      <label class="label">
        Model
        <ModelSelect models={modelStore.list} bind:value={modelId} />
      </label>
      <div>
        <label class="label" for="batch-voice">Voice</label>
        <VoiceSelect id="batch-voice" bind:value={voiceId} {builtin} {saved} {modelId} />
        <VoiceHint voice={voiceId} {builtin} {saved} {modelId} />
      </div>
    </div>
    {#if model}
      <details>
        <summary class="cursor-pointer text-body font-medium">Language and settings</summary>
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
    <button type="button" class="btn btn-primary" aria-disabled={blocked} onclick={submit}>
      Generate batch
    </button>
  </section>

  {#if batchId}
    <div class="my-4 flex flex-wrap items-center gap-3">
      <progress
        class="progress h-2 w-64"
        aria-label="Batch progress"
        max={jobs.length || 1}
        value={finished}
      ></progress>
      <span class="text-body">{finished} of {jobs.length || lines.length} done</span>
      {#if jobs.some((j) => j.status === 'complete')}
        <a class="btn-sm" href={getBatchZipUrl(batchId)} rel="external" download>
          <Icon name="download" size={14} /> Download ZIP
        </a>
      {/if}
    </div>
    <div class="card-grid">
      {#each jobs as job (job.id)}
        <JobCard {job} modelName={modelStore.get(job.model_id)?.name ?? job.model_id} />
      {/each}
    </div>
  {/if}
</PageShell>
