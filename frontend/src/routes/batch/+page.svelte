<script lang="ts">
  import { announce } from '#lib/announce.svelte.js';
  import { errorText } from '#lib/api/client.js';
  import {
    batchGenerate,
    getBatchStatus,
    getBatchZipUrl,
    isFinished,
    type TTSJob,
  } from '#lib/api/tts.js';
  import { listVoices, type VoiceProfile } from '#lib/api/voices.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import JobCard from '#lib/components/jobs/JobCard.svelte';
  import ModelSelect from '#lib/components/ModelSelect.svelte';
  import Icon from '#lib/components/ui/Icon.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';

  const MAX_LINES = 100;

  let script = $state('');
  let modelId = $state('');
  let voiceId = $state('');
  let format = $state<'wav' | 'mp3' | 'ogg'>('wav');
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

  $effect(() => {
    const id = modelId;
    voiceId = '';
    voices = [];
    if (!id) return;
    void listVoices(id)
      .then((r) => {
        if (id === modelId) voices = r.voices;
      })
      .catch(() => {});
  });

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
        output_format: format,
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
    <div class="grid gap-3 sm:grid-cols-3">
      <label class="label">
        Model
        <ModelSelect models={modelStore.list} bind:value={modelId} />
      </label>
      <label class="label">
        Voice
        <select class="select mt-1" bind:value={voiceId}>
          <option value="">Default voice</option>
          {#each voices as v (v.id)}
            <option value={v.id}>{v.name}</option>
          {/each}
        </select>
      </label>
      <label class="label">
        Format
        <select class="select mt-1" bind:value={format}>
          <option value="wav">WAV</option>
          <option value="mp3">MP3</option>
          <option value="ogg">OGG</option>
        </select>
      </label>
    </div>
    <button
      type="button"
      class="btn btn-primary"
      aria-disabled={blocked}
      onclick={submit}
    >
      Generate batch
    </button>
  </section>

  {#if batchId}
    <div class="my-4 flex flex-wrap items-center gap-3">
      <progress class="h-2 w-64" aria-label="Batch progress" max={jobs.length || 1} value={finished}></progress>
      <span class="text-body">{finished} of {jobs.length || lines.length} done</span>
      {#if jobs.some((j) => j.status === 'complete')}
        <a class="btn-sm" href={getBatchZipUrl(batchId)} download>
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
