<!-- State, tier and abilities of a model, with load and unload. -->
<script lang="ts">
  import { errorText } from '$lib/api/client';
  import { loadModel, unloadModel } from '$lib/api/models';
  import { STATE_CHIP, STATE_LABEL, TIER_LABEL, type ModelInfo } from '$lib/models';
  import { modelStore } from '$lib/stores/models.svelte';
  import { toast } from '$lib/stores/toast.svelte';
  import Icon from './ui/Icon.svelte';

  let { model }: { model: ModelInfo } = $props();

  let busy = $state(false);

  async function change(action: (id: string) => Promise<void>) {
    busy = true;
    try {
      await action(model.id);
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
      await modelStore.refresh();
    }
  }
</script>

<div class="flex flex-wrap items-center gap-1.5">
  <span class="chip {STATE_CHIP[model.state]}">
    {#if model.state === 'loading' || busy}
      <Icon name="loader-circle" size={12} class="animate-spin" />
    {/if}
    {STATE_LABEL[model.state]}
  </span>
  {#if model.tier}<span class="chip chip-accent">{TIER_LABEL[model.tier]}</span>{/if}
  {#if model.cloning}<span class="chip">Cloning</span>{/if}
  {#if model.streaming}<span class="chip">Streaming</span>{/if}
  {#if model.dialogue}<span class="chip">Dialogue</span>{/if}
  <span class="grow"></span>
  {#if model.state === 'loaded'}
    <button type="button" class="btn-sm" disabled={busy} onclick={() => change(unloadModel)}>
      Unload
    </button>
  {:else if model.state === 'idle'}
    <button type="button" class="btn-sm" disabled={busy} onclick={() => change(loadModel)}>
      Load now
    </button>
  {/if}
</div>
{#if model.state === 'loading' && model.loadSeconds}
  <p class="text-meta text-fg-3">Usually takes about {Math.round(model.loadSeconds)} s.</p>
{/if}
