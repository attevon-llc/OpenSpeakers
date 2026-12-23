<script lang="ts">
  import { resolve } from '$app/paths';
  import { languageName } from '#lib/format.js';
  import { JOBS, jobOf } from '#lib/modelJobs.js';
  import { groupByTier, type ModelInfo } from '#lib/models.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import JobIcon from '#lib/components/JobIcon.svelte';
  import ModelSettingsDialog from '#lib/components/ModelSettingsDialog.svelte';
  import ModelState from '#lib/components/ModelState.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';

  const idle = $derived(modelStore.idleSeconds);

  const CAPABILITIES = [
    ['cloning', 'Cloning'],
    ['streaming', 'Streaming'],
    ['dialogue', 'Dialogue'],
  ] as const;
  let search = $state('');
  let wanted = $state<(typeof CAPABILITIES)[number][0][]>([]);
  const shown = $derived(
    modelStore.all.filter(
      (m) =>
        `${m.name} ${m.description}`.toLowerCase().includes(search.trim().toLowerCase()) &&
        wanted.every((key) => m[key])
    )
  );
  let editing = $state<ModelInfo | null>(null);
</script>

<PageShell title="Models">
  <PageHeader
    title="Models"
    description="A model is loaded into GPU memory on first use. Load one ahead of time to skip the wait{idle
      ? `; idle models unload after ${Math.round(idle / 60)} min`
      : ''}."
  />

  <div class="mb-4 flex flex-wrap items-center gap-4">
    <input
      class="input max-w-xs"
      type="search"
      aria-label="Search models"
      placeholder="Search models"
      bind:value={search}
    />
    <fieldset class="flex flex-wrap gap-3">
      <legend class="sr-only">Show only models with</legend>
      {#each CAPABILITIES as [key, label] (key)}
        <label class="flex items-center gap-2 text-body">
          <input type="checkbox" value={key} bind:group={wanted} />
          {label}
        </label>
      {/each}
    </fieldset>
  </div>

  {#if modelStore.error}
    <ErrorState message={modelStore.error} onretry={() => modelStore.refresh()} />
  {/if}
  {#if modelStore.loading}
    <Skeleton count={6} />
  {:else if !modelStore.all.length}
    <EmptyState icon="cpu" title="No models registered" />
  {:else if !shown.length}
    <EmptyState icon="cpu" title="No model matches the filters" />
  {/if}

  {#each groupByTier(shown) as group (group.label)}
    <section class="mb-6">
      <h2 class="mb-2 text-title font-semibold">{group.label}</h2>
      <div class="card-grid">
        {#each group.models as m (m.id)}
          {const job = $derived(jobOf(m))}
          <article class="surface flex flex-col gap-2 p-3">
            <div class="flex items-center gap-3">
              <JobIcon {job} />
              <div class="min-w-0">
                <p class="text-meta text-fg-3">{JOBS[job].name}</p>
                <h3 class="text-body font-semibold break-words" title={m.hfRepo || m.id}>
                  {#if m.hfRepo}
                    <a
                      class="underline-offset-2 hover:underline"
                      href="https://huggingface.co/{m.hfRepo}"
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {m.name}
                    </a>
                  {:else}
                    {m.name}
                  {/if}
                </h3>
              </div>
            </div>
            <p class="text-meta text-fg-2">{m.description || m.help}</p>
            <p class="text-meta text-fg-3">
              {[
                `${m.vramGb} GB VRAM`,
                m.languages.slice(0, 6).map(languageName).join(', ') +
                  (m.languages.length > 6 ? ` and ${m.languages.length - 6} more` : ''),
                m.license,
              ]
                .filter(Boolean)
                .join(' · ')}
            </p>
            <div class="mt-auto"><ModelState model={m} /></div>
            <div class="flex gap-2">
              {#if m.enabled}
                <a class="btn-sm grow" href={resolve(`/tts?model=${m.id}`)}>
                  Use in Speech<span class="sr-only">: {m.name}</span>
                </a>
              {/if}
              <button type="button" class="btn-sm grow" onclick={() => (editing = m)}>
                Settings<span class="sr-only">: {m.name}</span>
              </button>
            </div>
          </article>
        {/each}
      </div>
    </section>
  {/each}

  {#if editing}
    <ModelSettingsDialog model={editing} onclose={() => (editing = null)} />
  {/if}
</PageShell>
