<!-- One model's card, switches and limits. Saved settings apply without a restart. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { errorText } from '#lib/api/client.js';
  import { getModelSettings, saveModelSettings } from '#lib/api/settings.js';
  import {
    formFrom,
    gpuLabel,
    patchFrom,
    type ModelSettings,
    type SettingsForm,
  } from '#lib/modelSettings.js';
  import type { ModelInfo } from '#lib/models.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import Modal from './Modal.svelte';
  import ErrorState from './ui/ErrorState.svelte';
  import Skeleton from './ui/Skeleton.svelte';

  let { model, onclose }: { model: ModelInfo; onclose: () => void } = $props();

  let settings = $state<ModelSettings | null>(null);
  let form = $state<SettingsForm | null>(null);
  let problem = $state('');
  let saving = $state(false);

  function show(next: ModelSettings) {
    settings = next;
    form = formFrom(next);
  }

  async function load() {
    problem = '';
    try {
      show(await getModelSettings(model.id));
    } catch (err) {
      problem = errorText(err);
    }
  }
  onMount(() => void load());

  async function save(event: SubmitEvent) {
    event.preventDefault();
    if (saving || !settings || !form) return;
    saving = true;
    problem = '';
    try {
      show(await saveModelSettings(model.id, patchFrom(settings, form)));
      await modelStore.reload();
      toast.success(`Settings of ${model.name} saved`);
      onclose();
    } catch (err) {
      problem = errorText(err);
    } finally {
      saving = false;
    }
  }
</script>

<Modal title="Settings: {model.name}" {onclose}>
  {#if problem}
    <ErrorState message={problem} onretry={settings ? undefined : load} />
  {/if}
  {#if settings && form}
    <form class="space-y-3" onsubmit={save}>
      <label class="label">
        GPU
        <select class="select mt-1" bind:value={form.gpu}>
          <option value="">Automatic (now GPU {settings.effective.gpu})</option>
          {#each settings.gpus as card (card.index)}
            <option
              value={String(card.index)}
              disabled={card.problem !== null && settings.gpu !== card.index}
            >
              {gpuLabel(card)}
            </option>
          {/each}
        </select>
      </label>
      <p class="text-meta text-fg-3">Needs about {settings.vram_gb} GB of GPU memory.</p>
      <label class="flex items-center gap-2 text-body">
        <input type="checkbox" bind:checked={form.enabled} />
        Enabled
      </label>
      <label class="flex items-center gap-2 text-body">
        <input type="checkbox" bind:checked={form.keepLoaded} />
        Keep loaded (never unloaded for being idle or to make room)
      </label>
      <label class="label">
        Unload after idle seconds (0 = never)
        <input
          class="input mt-1"
          type="number"
          min="0"
          max="86400"
          step="1"
          placeholder="Default: {settings.effective.idle_unload_seconds}"
          bind:value={() => form!.idle, (v) => (form!.idle = String(v ?? ''))}
        />
      </label>
      <label class="label">
        GPU memory cap in GB (0 = no cap)
        <input
          class="input mt-1"
          type="number"
          min="0"
          max="1000"
          step="any"
          placeholder="Default: {settings.effective.memory_cap_gb ?? 'no cap'}"
          bind:value={() => form!.cap, (v) => (form!.cap = String(v ?? ''))}
        />
      </label>
      <p class="text-meta text-fg-3">
        A new card, cap or a disabled model unloads it after its current job.
      </p>
      <div class="flex justify-end gap-2">
        <button type="button" class="btn" onclick={onclose}>Cancel</button>
        <button type="submit" class="btn btn-primary" aria-disabled={saving}>Save</button>
      </div>
    </form>
  {:else if !problem}
    <Skeleton count={1} />
  {/if}
</Modal>
