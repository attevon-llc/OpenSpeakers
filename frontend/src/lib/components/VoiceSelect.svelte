<!-- The default voice, saved voices and built-in voices of one model. -->
<script lang="ts">
  import type { BuiltinVoice, VoiceProfile } from '#lib/api/voices.js';
  import { groupVoices, voiceLabel } from '#lib/voices.js';

  let {
    id,
    value = $bindable(''),
    builtin,
    saved = [],
    modelId = '',
    disabled = false,
    none = 'Default voice',
  }: {
    id: string;
    value?: string;
    builtin: BuiltinVoice[];
    saved?: VoiceProfile[];
    /** Saved voices this model cannot use are listed with the reason, but cannot be picked. */
    modelId?: string;
    disabled?: boolean;
    none?: string;
  } = $props();
</script>

<select {id} class="select" bind:value {disabled}>
  <option value="">{none}</option>
  {#if saved.length}
    <optgroup label="My voices">
      {#each saved as v (v.id)}
        <option value={v.id} disabled={!!v.unfit[modelId]}>
          {v.name}{v.unfit[modelId] ? ` (${v.unfit[modelId]})` : ''}
        </option>
      {/each}
    </optgroup>
  {/if}
  {#each groupVoices(builtin) as group (group.label)}
    <optgroup label="Built-in: {group.label}">
      {#each group.voices as v (v.id)}
        <option value={v.id}>{voiceLabel(v)}</option>
      {/each}
    </optgroup>
  {/each}
</select>
