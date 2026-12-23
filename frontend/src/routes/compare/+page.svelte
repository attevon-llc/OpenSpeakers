<!-- The same text through up to four models, one after another. -->
<script lang="ts">
  import { rangeFill } from '#lib/actions/rangeFill.js';
  import { onMount } from 'svelte';
  import { getAudioUrl } from '#lib/api/tts.js';
  import { listVoices, type VoiceProfile } from '#lib/api/voices.js';
  import { languageName } from '#lib/format.js';
  import { Generation } from '#lib/generation.svelte.js';
  import { optionLabel, type ModelInfo } from '#lib/models.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import AudioPlayer from '#lib/components/AudioPlayer.svelte';
  import GenerationStatus from '#lib/components/GenerationStatus.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import VoiceSelect from '#lib/components/VoiceSelect.svelte';

  const MAX_MODELS = 4;

  let text = $state('The quick brown fox jumps over the lazy dog.');
  let picked = $state<string[]>([]);
  let results = $state<{ model: ModelInfo; run: Generation }[]>([]);
  let comparing = $state(false);
  let voiceId = $state('');
  let voices = $state<VoiceProfile[]>([]);
  let speed = $state(1);
  let language = $state('en');

  const languages = $derived(
    [...new Set(picked.flatMap((id) => modelStore.get(id)?.languages ?? []))].sort()
  );
  let batch = 0;

  const voice = $derived(voices.find((v) => v.id === voiceId));
  const unable = $derived(
    picked.flatMap((id) => {
      const model = modelStore.get(id);
      const reason = model?.cloning ? voice?.unfit[id] : 'cannot use a cloned voice';
      return voice && model && reason ? [`${model.name} (${reason})`] : [];
    })
  );

  onMount(async () => {
    voices = await listVoices()
      .then((r) => r.voices)
      .catch(() => []);
  });

  $effect(() => () => {
    batch++;
    for (const r of results) r.run.reset();
  });

  let compareButton = $state<HTMLButtonElement>();
  const blocked = $derived(comparing || !picked.length || !text.trim());

  async function cancelAll() {
    batch++;
    comparing = false;
    await Promise.all(results.map((r) => (r.run.busy ? r.run.cancel().catch(() => {}) : null)));
  }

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
      // A model that lacks the chosen language or speed control keeps its own.
      await run.start({
        model_id: model.id,
        text: text.trim(),
        voice_id: voiceId || null,
        language: model.languages.includes(language) ? language : model.languages[0],
        speed: model.speed ? speed : 1,
      });
    }
    comparing = false;
  }
</script>

<PageShell title="Compare">
  <PageHeader title="Compare" description="Hear the same text from up to four models." />

  <section class="surface space-y-3 p-4">
    <textarea class="input" rows="3" maxlength="1000" aria-label="Text" bind:value={text}
    ></textarea>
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
          {optionLabel(m)}
        </label>
      {/each}
    </fieldset>
    <div class="flex flex-wrap items-end gap-4">
      <div>
        <label class="label" for="compare-voice">Voice</label>
        <VoiceSelect id="compare-voice" bind:value={voiceId} builtin={[]} saved={voices} />
      </div>
      <label class="label mb-0">
        Language
        <select class="select mt-1" bind:value={language}>
          {#each languages.length ? languages : ['en'] as code (code)}
            <option value={code}>{languageName(code)}</option>
          {/each}
        </select>
      </label>
      <label class="label mb-0">
        Speed {speed.toFixed(1)}x
        <input
          class="range block"
          type="range"
          min="0.5"
          max="2"
          step="0.1"
          bind:value={speed}
          {@attach rangeFill(speed)}
        />
      </label>
    </div>
    {#if unable.length}
      <p class="text-meta text-danger-text" role="alert">
        {voice?.name} will not be used by: {unable.join(', ')}. Those models report an error.
      </p>
    {/if}
    <button
      type="button"
      class="btn btn-primary"
      bind:this={compareButton}
      aria-disabled={blocked}
      onclick={compare}
    >
      Compare
    </button>
    {#if comparing}
      <button type="button" class="btn" onclick={cancelAll}>Cancel all</button>
    {/if}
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
