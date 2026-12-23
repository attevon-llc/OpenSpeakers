<!-- What every model uses unless its own settings say otherwise. -->
<script lang="ts">
  import { resolve } from '$app/paths';
  import { onMount } from 'svelte';
  import { errorText } from '#lib/api/client.js';
  import { getDefaultSettings, saveDefaultSettings } from '#lib/api/settings.js';
  import { optionalNumber, type DefaultSettings } from '#lib/modelSettings.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import ErrorState from './ui/ErrorState.svelte';
  import Skeleton from './ui/Skeleton.svelte';

  let defaults = $state<DefaultSettings | null>(null);
  let idle = $state('');
  let cap = $state('');
  let problem = $state('');
  let saving = $state(false);

  function show(next: DefaultSettings) {
    defaults = next;
    idle = String(next.idle_unload_seconds ?? '');
    cap = String(next.memory_cap_gb ?? '');
  }

  async function load() {
    problem = '';
    try {
      show(await getDefaultSettings());
    } catch (err) {
      problem = errorText(err);
    }
  }
  onMount(() => void load());

  async function save(event: SubmitEvent) {
    event.preventDefault();
    if (saving) return;
    saving = true;
    problem = '';
    try {
      show(
        await saveDefaultSettings({
          idle_unload_seconds: optionalNumber(idle),
          memory_cap_gb: optionalNumber(cap),
        })
      );
      toast.success('Model defaults saved');
    } catch (err) {
      problem = errorText(err);
    } finally {
      saving = false;
    }
  }
</script>

<section class="surface space-y-3 p-4">
  <h2 class="text-title font-semibold">Model defaults</h2>
  <p class="text-meta text-fg-3">
    Used by every model without its own value. Set one model on the
    <a class="text-accent-text underline" href={resolve('/models')}>Models page</a>.
  </p>
  {#if problem}
    <ErrorState message={problem} onretry={defaults ? undefined : load} />
  {/if}
  {#if defaults}
    <form class="space-y-3" onsubmit={save}>
      <label class="label">
        Unload after idle seconds (0 = never)
        <input
          class="input mt-1"
          type="number"
          min="0"
          max="86400"
          step="1"
          placeholder="Default: {defaults.effective.idle_unload_seconds}"
          bind:value={() => idle, (v) => (idle = String(v ?? ''))}
        />
      </label>
      <label class="label">
        GPU memory cap in GB (0 = no cap)
        <input
          class="input mt-1"
          type="number"
          min="0"
          max="1000"
          step="any"
          placeholder="Default: {defaults.effective.memory_cap_gb ?? 'no cap'}"
          bind:value={() => cap, (v) => (cap = String(v ?? ''))}
        />
      </label>
      <button type="submit" class="btn" aria-disabled={saving}>Save defaults</button>
    </form>
  {:else if !problem}
    <Skeleton count={1} />
  {/if}
</section>
