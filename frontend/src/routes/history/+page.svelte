<script lang="ts">
  import { resolve } from '$app/paths';
  import { onMount } from 'svelte';
  import { announce, focusMain } from '#lib/announce.svelte.js';
  import { errorText } from '#lib/api/client.js';
  import {
    cancelJob,
    deleteJobs,
    getAudioUrl,
    isFinished,
    listJobs,
    type JobStatus,
    type TTSJob,
  } from '#lib/api/tts.js';
  import { sortByMatch } from '#lib/jobs.js';
  import { Selection } from '#lib/selection.svelte.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import BulkBar from '#lib/components/BulkBar.svelte';
  import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
  import JobCard from '#lib/components/jobs/JobCard.svelte';
  import JobDrawer from '#lib/components/jobs/JobDrawer.svelte';
  import ModelSelect from '#lib/components/ModelSelect.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import Icon from '#lib/components/ui/Icon.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';

  let jobs = $state<TTSJob[]>([]);
  let total = $state(0);
  let pageNumber = 1;
  let loading = $state(true);
  let problem = $state('');
  let model = $state('');
  let status = $state<JobStatus | ''>('');
  let search = $state('');
  let order = $state<'date' | 'match'>('date');
  let openId = $state('');
  let confirming = $state(false);
  let request = 0;
  const selection = new Selection();
  const open = $derived(jobs.find((j) => j.id === openId));
  // Sorts what is loaded; the server pages by date.
  const shown = $derived(order === 'match' ? sortByMatch(jobs) : jobs);

  async function load(next = 1) {
    const mine = ++request;
    loading = true;
    problem = '';
    try {
      const res = await listJobs({
        page: next,
        page_size: 24,
        model_id: model || undefined,
        status: status || undefined,
        search: search.trim() || undefined,
      });
      if (mine !== request) return;
      const known = new Set(next === 1 ? [] : jobs.map((j) => j.id));
      jobs = [...(next === 1 ? [] : jobs), ...res.jobs.filter((j) => !known.has(j.id))];
      total = res.total;
      pageNumber = next;
      announce(`${jobs.length} of ${total} shown`);
      selection.keep(jobs.map((j) => j.id));
    } catch (err) {
      if (mine === request) problem = errorText(err);
    } finally {
      if (mine === request) loading = false;
    }
  }

  let debounce: ReturnType<typeof setTimeout>;
  function searchSoon() {
    clearTimeout(debounce);
    debounce = setTimeout(() => load(), 300);
  }

  onMount(() => {
    void load();
    return () => clearTimeout(debounce);
  });

  async function cancel(id: string) {
    try {
      await cancelJob(id);
      openId = '';
      await load();
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  function download() {
    for (const job of jobs) {
      if (!selection.has(job.id) || job.status !== 'complete') continue;
      const link = document.createElement('a');
      link.href = getAudioUrl(job.id);
      link.download = '';
      link.click();
    }
  }

  async function remove() {
    confirming = false;
    const ids = jobs.filter((j) => selection.has(j.id) && isFinished(j.status)).map((j) => j.id);
    if (!ids.length) return void toast.info('Only finished generations can be deleted.');
    try {
      await deleteJobs(ids);
      toast.success(`${ids.length} deleted`);
      selection.clear();
      await load();
      focusMain();
    } catch (err) {
      toast.error(errorText(err));
    }
  }
</script>

<PageShell title="History">
  <PageHeader title="History" description="Everything you have generated." />

  <div class="mb-4 flex flex-wrap gap-2">
    <input
      class="input max-w-xs"
      type="search"
      aria-label="Search text"
      placeholder="Search text"
      bind:value={search}
      oninput={searchSoon}
    />
    <div class="w-full max-w-xs">
      <ModelSelect
        models={modelStore.list}
        bind:value={
          () => model,
          (v) => {
            model = v;
            void load();
          }
        }
        anyLabel="All models"
      />
    </div>
    <select class="select max-w-40" aria-label="Status" bind:value={status} onchange={() => load()}>
      <option value="">Any status</option>
      <option value="complete">Done</option>
      <option value="running">Running</option>
      <option value="pending">Queued</option>
      <option value="failed">Failed</option>
      <option value="cancelled">Cancelled</option>
    </select>
    <select class="select max-w-48" aria-label="Sort" bind:value={order}>
      <option value="date">Newest first</option>
      <option value="match">Best voice match first</option>
    </select>
    <button
      type="button"
      class="btn btn-ghost btn-icon"
      aria-label="Refresh"
      onclick={() => load()}
    >
      <Icon name="refresh-cw" />
    </button>
  </div>

  {#if problem}
    <ErrorState message={problem} onretry={() => load()} />
  {:else if loading && !jobs.length}
    <Skeleton count={6} />
  {:else if !jobs.length}
    <EmptyState icon="history" title="Nothing here yet">
      {#snippet action()}
        <a href={resolve('/tts')} class="btn btn-primary">Generate speech</a>
      {/snippet}
    </EmptyState>
  {:else}
    <div class="card-grid">
      {#each shown as job (job.id)}
        <JobCard
          {job}
          modelName={modelStore.get(job.model_id)?.name ?? job.model_id}
          selected={selection.has(job.id)}
          onselect={() => selection.toggle(job.id)}
          onopen={() => (openId = job.id)}
        />
      {/each}
    </div>
    {#if jobs.length < total}
      <div class="mt-4 text-center">
        <button type="button" class="btn" disabled={loading} onclick={() => load(pageNumber + 1)}>
          Load more ({jobs.length} of {total})
        </button>
      </div>
    {/if}
  {/if}

  <BulkBar {selection} all={jobs.map((j) => j.id)}>
    {#snippet actions()}
      <button type="button" class="btn-sm" onclick={download}>
        <Icon name="download" size={14} /> Download
      </button>
      <button type="button" class="btn-sm btn-danger" onclick={() => (confirming = true)}>
        <Icon name="trash-2" size={14} /> Delete
      </button>
    {/snippet}
  </BulkBar>
</PageShell>

{#if open}
  <JobDrawer
    job={open}
    modelName={modelStore.get(open.model_id)?.name ?? open.model_id}
    oncancel={() => cancel(open.id)}
    onclose={() => (openId = '')}
  />
{/if}

{#if confirming}
  <ConfirmDialog
    title="Delete the selected generations?"
    message="Finished jobs and their audio are removed. This cannot be undone."
    onconfirm={remove}
    oncancel={() => (confirming = false)}
  />
{/if}
