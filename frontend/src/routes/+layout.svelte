<script lang="ts">
  import { resolve } from '$app/paths';
  import '../app.css';
  import { onMount, type Snippet } from 'svelte';
  import Announcer from '#lib/components/Announcer.svelte';
  import AppSidebar from '#lib/components/shell/AppSidebar.svelte';
  import ShortcutsDialog from '#lib/components/ShortcutsDialog.svelte';
  import Toasts from '#lib/components/Toasts.svelte';
  import { limitsStore } from '#lib/stores/limits.svelte.js';
  import { modelStore } from '#lib/stores/models.svelte.js';

  let { children }: { children: Snippet } = $props();

  onMount(() => {
    void limitsStore.load();
    return modelStore.watch();
  });
</script>

<a
  href="#main"
  class="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-control focus:bg-surface-3 focus:px-3 focus:py-2"
>
  Skip to content
</a>
<div class="min-h-dvh md:flex">
  <AppSidebar />
  <div class="min-w-0 flex-1">
    <header
      class="flex flex-wrap items-center justify-end gap-2 border-b border-line px-4 py-2 md:px-6"
    >
      {#each modelStore.active as m (m.id)}
        <a
          href={resolve('/models')}
          class="chip {m.state === 'loaded' ? 'chip-success' : 'chip-warn'}"
        >
          {m.name}: {m.state}
        </a>
      {:else}
        <a href={resolve('/models')} class="chip">No model loaded</a>
      {/each}
      {#if modelStore.gpu?.vram_used_gb != null && modelStore.gpu.vram_total_gb != null}
        <span class="chip">
          GPU {modelStore.gpu.vram_used_gb.toFixed(1)} / {modelStore.gpu.vram_total_gb.toFixed(0)} GB
        </span>
      {/if}
    </header>
    <main id="main" tabindex="-1">
      {@render children()}
    </main>
  </div>
</div>

<Toasts />
<ShortcutsDialog />
<Announcer />
