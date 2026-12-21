<!-- The same text through up to four models, one after another. -->
<script lang="ts">
  import { getAudioUrl } from '#lib/api/tts.js';
  import { Generation } from '#lib/generation.svelte.js';
  import type { ModelInfo } from '#lib/models.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import AudioPlayer from '#lib/components/AudioPlayer.svelte';
  import GenerationStatus from '#lib/components/GenerationStatus.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';

  const MAX_MODELS = 4;

  let text = $state('The quick brown fox jumps over the lazy dog.');
  let picked = $state<string[]>([]);
  let results = $state<{ model: ModelInfo; run: Generation }[]>([]);
  let comparing = $state(false);
  let batch = 0;

  $effect(() => () => {
    batch++;
    for (const r of results) r.run.reset();
  });

  let compareButton = $state<HTMLButtonElement>();
  const blocked = $derived(comparing || !picked.length || !text.trim());

  async function compare() {
    if (blocked) return;
    const mine = ++batch;
    comparing = true;
    for (const r of results) r.run.reset();
    results = picked.flatMap((id) => {
      const model = modelStore.get(id);
      return model ? [{ model, run: new Generation() }] : [];
    });
    // One GPU: running them in parallel would only queue them.
    for (const { model, run } of results) {
      if (mine !== batch) return;
      await run.start({ model_id: model.id, text: text.trim() });
    }
    comparing = false;
  }
</script>

<PageShell title="Compare">
  <PageHeader title="Compare" description="Hear the same text from up to four models." />

  <section class="surface space-y-3 p-4">
    <textarea class="input" rows="3" maxlength="1000" aria-label="Text" bind:value={text}></textarea>
    <fieldset class="flex flex-wrap gap-x-4 gap-y-2">
      <legend class="label">Models</legend>
      {#each modelStore.list as m (m.id)}
        <label class="flex items-center gap-2 text-body">
          <input
            type="checkbox"
            value={m.id}
            bind:group={picked}
            disabled={comparing || (picked.length >= MAX_MODELS && !picked.includes(m.id))}
          />
          {m.name}
        </label>
      {/each}
    </fieldset>
    <button
      type="button"
      class="btn btn-primary"
      bind:this={compareButton}
      aria-disabled={blocked}
      onclick={compare}
    >
      Compare
    </button>
  </section>

  <div class="card-grid mt-4">
    {#each results as { model, run } (model.id)}
      <article class="surface space-y-2 p-3">
        <h2 class="text-title font-semibold">{model.name}</h2>
        {#if run.phase === 'idle'}
          <p class="text-meta text-fg-3">{comparing ? 'Waiting its turn' : 'Not run'}</p>
        {/if}
        <GenerationStatus {run} name={model.name} oncancel={() => compareButton?.focus()} />
        {#if run.phase === 'complete' && run.job}
          <AudioPlayer src={getAudioUrl(run.job.id)} />
          <p class="text-meta text-fg-3">
            Generated in {((run.job.processing_time_ms ?? 0) / 1000).toFixed(1)} s
          </p>
        {/if}
      </article>
    {/each}
  </div>
</PageShell>
