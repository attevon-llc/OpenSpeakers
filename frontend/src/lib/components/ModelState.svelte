<!-- State, tier and abilities of a model, with load and unload. -->
<script lang="ts">
  import { announce } from '#lib/announce.svelte.js';
  import { errorText } from '#lib/api/client.js';
  import { loadModel, unloadModel } from '#lib/api/models.js';
  import { STATE_CHIP, STATE_LABEL, TIER_LABEL, type ModelInfo } from '#lib/models.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import Icon from './ui/Icon.svelte';

  let { model }: { model: ModelInfo } = $props();

  let busy = $state(false);
  const loaded = $derived(model.state === 'loaded' || model.state === 'unloading');
  const waiting = $derived(busy || model.state === 'loading' || model.state === 'unloading');
  const offline = $derived(model.state === 'offline');

  async function toggle() {
    if (waiting || offline) return;
    const [action, message] = loaded ? [unloadModel, 'Unload'] : [loadModel, 'Load'];
    busy = true;
    try {
      await action(model.id);
      announce(`${message} requested for ${model.name}`);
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
    {#if waiting}
      <Icon name="loader-circle" size={12} class="animate-spin" />
    {/if}
    {STATE_LABEL[model.state]}
  </span>
  <span class="chip chip-accent">{TIER_LABEL[model.tier]}</span>
  {#if model.cloning}<span class="chip">Cloning</span>{/if}
  {#if model.streaming}<span class="chip">Streaming</span>{/if}
  {#if model.dialogue}<span class="chip">Dialogue</span>{/if}
  {#if !model.enabled}<span class="chip chip-warn">Disabled</span>{/if}
  <span class="grow"></span>
  {#if model.enabled || loaded}
    <button type="button" class="btn-sm" aria-disabled={waiting || offline} onclick={toggle}>
      {loaded ? 'Unload' : 'Load now'}<span class="sr-only">: {model.name}</span>
    </button>
  {/if}
</div>
{#if model.state === 'loading' && model.loadSeconds}
  <p class="text-meta text-fg-3">Usually takes about {Math.round(model.loadSeconds)} s.</p>
{/if}
