<script lang="ts">
  import '../app.css';
  import { onMount, type Snippet } from 'svelte';
  import AppSidebar from '$lib/components/shell/AppSidebar.svelte';
  import Toasts from '$lib/components/Toasts.svelte';
  import { modelStore } from '$lib/stores/models.svelte';

  let { children }: { children: Snippet } = $props();

  onMount(() => modelStore.watch());
</script>

<div class="min-h-dvh md:flex">
  <AppSidebar />
  <div class="min-w-0 flex-1">
    <div
      class="flex flex-wrap items-center justify-end gap-2 border-b border-line px-4 py-2 md:px-6"
    >
      {#each modelStore.active as m (m.id)}
        <a href="/models" class="chip {m.state === 'loaded' ? 'chip-success' : 'chip-warn'}">
          {m.name}: {m.state}
        </a>
      {:else}
        <a href="/models" class="chip">No model loaded</a>
      {/each}
      {#if modelStore.gpu}
        <span class="chip">
          GPU {modelStore.gpu.vram_used_gb.toFixed(1)} / {modelStore.gpu.vram_total_gb.toFixed(0)} GB
        </span>
      {/if}
    </div>
    <main>
      {@render children()}
    </main>
  </div>
</div>

<Toasts />
