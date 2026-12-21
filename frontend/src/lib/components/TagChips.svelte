<!-- Inline markers the model reads, inserted into the text. -->
<script lang="ts">
  let {
    tags,
    hint = '',
    oninsert,
  }: { tags: string[]; hint?: string; oninsert: (tag: string) => void } = $props();
</script>

{#if tags.length}
  <div class="flex flex-wrap gap-1" role="group" aria-label="Insert a tag">
    {#each tags as tag (tag)}
      <button type="button" class="chip" onclick={() => oninsert(tag)}>{tag}</button>
    {/each}
  </div>
{/if}
{#if hint}<p class="text-meta text-fg-2">{hint}</p>{/if}
