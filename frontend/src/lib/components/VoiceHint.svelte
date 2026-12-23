<!-- What is worth knowing about the chosen voice. -->
<script lang="ts">
  import { resolve } from '$app/paths';
  import type { BuiltinVoice, VoiceProfile } from '#lib/api/voices.js';
  import { matchTier } from '#lib/format.js';

  let {
    voice,
    builtin,
    saved,
    modelId,
  }: { voice: string; builtin: BuiltinVoice[]; saved: VoiceProfile[]; modelId: string } = $props();

  const preset = $derived(builtin.find((v) => v.id === voice));
  const profile = $derived(saved.find((v) => v.id === voice));
</script>

{#if preset?.description}
  <p class="text-meta text-fg-2">{preset.description}</p>
{:else if profile}
  {#if profile.unfit[modelId]}
    <p class="text-meta text-danger-text" role="alert">
      {profile.name} does not fit this model: it {profile.unfit[modelId]}.
    </p>
  {/if}
  {#if profile.avg_similarity != null}
    <span class="chip {matchTier(profile.avg_similarity).chip}">
      Average match {profile.avg_similarity.toFixed(2)} ({profile.similarity_count} scored)
    </span>
  {/if}
  {#if !profile.reference_text}
    <p class="text-meta text-fg-2">
      This voice has no transcript. <a class="underline" href={resolve('/clone')}>Add one</a> for a closer
      match.
    </p>
  {/if}
{/if}
