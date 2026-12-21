<!-- Turn-by-turn input for models that take multi-speaker scripts. -->
<script lang="ts">
  import { tick, untrack } from 'svelte';
  import { formatScript, parseScript } from '#lib/dialogue.js';
  import Icon from './ui/Icon.svelte';

  let {
    format,
    value = $bindable(''),
    disabled = false,
  }: { format: string; value?: string; disabled?: boolean } = $props();

  // Seeded once from the text already typed, padded to two turns.
  const seed = untrack(() => parseScript(value));
  while (seed.length < 2) seed.push({ speaker: seed.length ? 1 : 0, text: '' });
  let turns = $state(seed.map((turn, id) => ({ id, ...turn })));
  let nextId = seed.length;
  let box = $state<HTMLDivElement>();

  const sync = () => (value = formatScript(format, turns));
  const focusLine = (index: number) =>
    box?.querySelectorAll('textarea')[Math.max(0, index)]?.focus();

  async function remove(index: number) {
    turns.splice(index, 1);
    sync();
    await tick();
    focusLine(index - 1);
  }

  async function add() {
    turns.push({ id: nextId++, speaker: turns.at(-1)?.speaker === 0 ? 1 : 0, text: '' });
    await tick();
    focusLine(turns.length - 1);
  }
</script>

<div class="space-y-2" bind:this={box}>
  {#each turns as turn, i (turn.id)}
    <div class="flex items-start gap-2">
      <select
        class="select w-32"
        aria-label="Speaker for line {i + 1}"
        bind:value={turn.speaker}
        onchange={sync}
        {disabled}
      >
        <option value={0}>Speaker 1</option>
        <option value={1}>Speaker 2</option>
      </select>
      <textarea
        class="input"
        rows="2"
        aria-label="Line {i + 1}"
        bind:value={turn.text}
        oninput={sync}
        {disabled}></textarea>
      <button
        type="button"
        class="btn btn-ghost btn-icon"
        aria-label="Remove line {i + 1}"
        disabled={disabled || turns.length === 1}
        onclick={() => remove(i)}
      >
        <Icon name="x" />
      </button>
    </div>
  {/each}
  <button type="button" class="btn-sm" disabled={disabled || turns.length >= 50} onclick={add}>
    <Icon name="plus" size={14} /> Add line
  </button>
</div>
