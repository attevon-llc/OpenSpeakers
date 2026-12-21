<!-- The default voice, saved voices and built-in voices of one model. -->
<script lang="ts">
  import type { BuiltinVoice, VoiceProfile } from '#lib/api/voices.js';
  import { groupVoices, voiceLabel } from '#lib/voices.js';

  let {
    id,
    value = $bindable(''),
    builtin,
    saved = [],
    disabled = false,
    none = 'Default voice',
  }: {
    id: string;
    value?: string;
    builtin: BuiltinVoice[];
    saved?: VoiceProfile[];
    disabled?: boolean;
    none?: string;
  } = $props();
</script>

<select {id} class="select" bind:value {disabled}>
  <option value="">{none}</option>
  {#if saved.length}
    <optgroup label="My voices">
      {#each saved as v (v.id)}
        <option value={v.id}>{v.name}</option>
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
