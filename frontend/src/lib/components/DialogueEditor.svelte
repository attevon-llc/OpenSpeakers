<!-- Turn-by-turn input for models that take multi-speaker scripts. -->
<script lang="ts">
  import Icon from './ui/Icon.svelte';

  let {
    format,
    value = $bindable(''),
    disabled = false,
  }: { format: string; value?: string; disabled?: boolean } = $props();

  const FORMATS = {
    dia: { speakers: ['[S1]', '[S2]'], separator: ' ', join: ' ' },
    vibevoice: { speakers: ['Speaker 0', 'Speaker 1'], separator: ': ', join: '\n' },
  };
  const spec = $derived(format === 'dia' ? FORMATS.dia : FORMATS.vibevoice);

  let nextId = 2;
  let turns = $state([
    { id: 0, speaker: 0, text: '' },
    { id: 1, speaker: 1, text: '' },
  ]);

  function sync() {
    value = turns
      .filter((t) => t.text.trim())
      .map((t) => `${spec.speakers[t.speaker]}${spec.separator}${t.text.trim()}`)
      .join(spec.join);
  }
</script>

<div class="space-y-2">
  {#each turns as turn (turn.id)}
    <div class="flex items-start gap-2">
      <select
        class="select w-32"
        aria-label="Speaker"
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
        aria-label="Line"
        bind:value={turn.text}
        oninput={sync}
        {disabled}
      ></textarea>
      <button
        type="button"
        class="btn btn-ghost btn-icon"
        aria-label="Remove line"
        disabled={disabled || turns.length === 1}
        onclick={() => {
          turns = turns.filter((t) => t.id !== turn.id);
          sync();
        }}
      >
        <Icon name="x" />
      </button>
    </div>
  {/each}
  <button
    type="button"
    class="btn-sm"
    disabled={disabled || turns.length >= 50}
    onclick={() =>
      turns.push({ id: nextId++, speaker: 1 - (turns.at(-1)?.speaker ?? 1), text: '' })}
  >
    <Icon name="plus" size={14} /> Add line
  </button>
</div>
