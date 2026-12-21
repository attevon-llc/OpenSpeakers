<!-- A model dropdown grouped into Live and Quality. -->
<script lang="ts">
  import { groupByTier, type ModelInfo } from '#lib/models.js';

  let {
    models,
    value = $bindable(''),
    id = 'model',
    disabled = false,
    anyLabel,
  }: {
    models: ModelInfo[];
    value?: string;
    id?: string;
    disabled?: boolean;
    anyLabel?: string;
  } = $props();
</script>

<!-- With `anyLabel` it is a filter with no visible label, so it names itself. -->
<select {id} class="select" bind:value {disabled} aria-label={anyLabel && 'Filter by model'}>
  {#if anyLabel}<option value="">{anyLabel}</option>{/if}
  {#each groupByTier(models) as group (group.label)}
    <optgroup label={group.label}>
      {#each group.models as m (m.id)}
        <option value={m.id}>{m.name}{m.state === 'loaded' ? ' (loaded)' : ''}</option>
      {/each}
    </optgroup>
  {/each}
</select>
