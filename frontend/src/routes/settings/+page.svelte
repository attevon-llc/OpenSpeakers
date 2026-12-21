<script lang="ts">
  import { onMount } from 'svelte';
  import { errorText, http } from '#lib/api/client.js';
  import { saveFormat, savedFormat } from '#lib/prefs.js';
  import ConnectCard from '#lib/components/ConnectCard.svelte';
  import ModelDefaultsCard from '#lib/components/ModelDefaultsCard.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';

  interface SystemInfo {
    gpu?: {
      available?: boolean;
      device_name?: string;
      vram_used_gb?: number;
      vram_total_gb?: number;
      nvidia_smi?: {
        utilization_pct?: number;
        temperature_c?: number;
        power_draw_w?: number;
        power_limit_w?: number;
      };
    };
    disk?: { used_gb?: number; free_gb?: number; total_gb?: number };
    audio_output_dir?: string;
    model_cache_dir?: string;
  }

  let info = $state<SystemInfo | null>(null);
  let problem = $state('');

  async function load() {
    problem = '';
    try {
      info = (await http.get<SystemInfo>('/system/info')).data;
    } catch (err) {
      problem = errorText(err);
    }
  }

  let format = $state(savedFormat());
  $effect(() => saveFormat(format));

  onMount(() => {
    void load();
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') void load();
    }, 5000);
    return () => clearInterval(timer);
  });

  const smi = $derived(info?.gpu?.nvidia_smi);

  const rows = $derived<[string, string][]>([
    ['GPU', info?.gpu?.device_name ?? 'Not visible to the API'],
    [
      'GPU memory',
      info?.gpu?.vram_total_gb
        ? `${info.gpu.vram_used_gb?.toFixed(1)} of ${info.gpu.vram_total_gb.toFixed(0)} GB used`
        : '',
    ],
    ['GPU load', smi?.utilization_pct != null ? `${smi.utilization_pct}%` : ''],
    ['GPU temperature', smi?.temperature_c != null ? `${smi.temperature_c} °C` : ''],
    [
      'GPU power',
      smi?.power_draw_w != null && smi.power_limit_w != null
        ? `${smi.power_draw_w.toFixed(0)} of ${smi.power_limit_w.toFixed(0)} W`
        : '',
    ],
    [
      'Disk',
      info?.disk?.total_gb ? `${info.disk.free_gb} GB free of ${info.disk.total_gb} GB` : '',
    ],
    ['Audio folder', info?.audio_output_dir ?? ''],
    ['Model folder', info?.model_cache_dir ?? ''],
  ]);
</script>

<PageShell title="Settings">
  <PageHeader title="Settings" description="The server, and how to connect other apps to it." />

  <div class="grid gap-4 lg:grid-cols-2">
    <ConnectCard />
    <div class="space-y-4">
      <section class="surface p-4">
        <h2 class="mb-3 text-title font-semibold">Server</h2>
        {#if problem}
          <ErrorState message={problem} onretry={load} />
        {:else if !info}
          <Skeleton count={1} />
        {:else}
          <dl class="space-y-2">
            {#each rows.filter((r) => r[1]) as [label, value] (label)}
              <div class="flex flex-wrap justify-between gap-2">
                <dt class="text-meta text-fg-3">{label}</dt>
                <dd class="text-meta break-all">{value}</dd>
              </div>
            {/each}
          </dl>
        {/if}
      </section>
      <ModelDefaultsCard />
      <section class="surface space-y-2 p-4">
        <h2 class="text-title font-semibold">Audio</h2>
        <label class="label">
          Default output format
          <select class="select mt-1" bind:value={format}>
            <option value="wav">WAV (lossless, larger)</option>
            <option value="mp3">MP3 (smaller)</option>
            <option value="ogg">OGG</option>
          </select>
        </label>
      </section>
      <section class="surface space-y-2 p-4 text-body text-fg-2">
        <h2 class="text-title font-semibold text-fg-1">About</h2>
        <p>
          OpenSpeakers is text to speech and voice cloning with open models, on your own GPU.
          Licensed AGPL-3.0; each model keeps its own licence. Only clone voices you have permission
          to use.
        </p>
        <p class="text-meta text-fg-3">
          Interface styling adapted from Cropwright (AGPL-3.0). Icons by Lucide (ISC). Fonts Inter
          and JetBrains Mono (OFL-1.1).
        </p>
        <a class="text-accent-text underline" href="/docs" target="_blank" rel="noopener">
          API documentation
        </a>
      </section>
    </div>
  </div>
</PageShell>
