<!--
  A play button and seek bar for a card. Lighter than the waveform player: nothing is fetched until
  it plays, so a page of cards stays quick.
-->
<script lang="ts">
  import { rangeFill } from '#lib/actions/rangeFill.js';
  import { formatTime } from '#lib/format.js';
  import Icon from './ui/Icon.svelte';

  let {
    src,
    label,
    length = 0,
    download = false,
    audio = $bindable(),
  }: {
    src: string;
    label: string;
    /** Seconds, where the server already knows. */
    length?: number;
    download?: boolean;
    audio?: HTMLAudioElement;
  } = $props();

  let paused = $state(true);
  let time = $state(0);
  let duration = $state(0);
  let failed = $state(false);

  const total = $derived(duration || length);
</script>

<div class="flex items-center gap-2">
  <audio
    {src}
    preload="none"
    bind:this={audio}
    bind:paused
    bind:currentTime={time}
    bind:duration
    onloadstart={() => (failed = false)}
    onerror={() => (failed = true)}
  ></audio>
  <button
    type="button"
    class="btn-sm btn-icon"
    aria-label="{paused ? 'Play' : 'Pause'} {label}"
    onclick={() => (paused = !paused)}
  >
    <Icon name={paused ? 'play' : 'pause'} />
  </button>
  <input
    type="range"
    defaultValue={0}
    class="range min-w-0 flex-1"
    min="0"
    max={total}
    step="0.01"
    disabled={!duration}
    bind:value={time}
    {@attach rangeFill(time)}
    aria-label="Position in {label}"
    aria-valuetext="{formatTime(time)} of {formatTime(total)}"
  />
  <span class="text-meta text-fg-3 tabular-nums">
    {formatTime(time)}{total ? ` / ${formatTime(total)}` : ''}
  </span>
  {#if download}
    <!-- The server's Content-Disposition names the file. -->
    <a
      class="btn-sm btn-ghost btn-icon"
      href={src}
      rel="external"
      download
      aria-label="Download {label}"
    >
      <Icon name="download" />
    </a>
  {/if}
</div>
{#if failed}<p class="text-meta text-danger-text" role="alert">
    This audio could not be played.
  </p>{/if}
