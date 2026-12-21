<script lang="ts">
  import type { Snippet } from 'svelte';
  import type { Selection } from '$lib/selection.svelte';

  let {
    selection,
    all,
    actions,
  }: { selection: Selection; all: string[]; actions: Snippet } = $props();
</script>

{#if selection.count > 0}
  <div
    class="sticky bottom-3 z-30 mt-4 flex flex-wrap items-center gap-2 rounded-card border border-accent-line bg-surface-3 p-2 shadow-e3"
    role="toolbar"
    aria-label="Selection actions"
  >
    <span class="px-2 text-body">{selection.count} selected</span>
    <button type="button" class="btn-sm btn-ghost" onclick={() => selection.selectAll(all)}>
      Select all
    </button>
    <button type="button" class="btn-sm btn-ghost" onclick={() => selection.clear()}>Clear</button>
    <span class="grow"></span>
    {@render actions()}
  </div>
{/if}
