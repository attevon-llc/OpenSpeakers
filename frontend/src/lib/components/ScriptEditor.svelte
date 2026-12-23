<!-- Long-form input: up to four speakers, each with a voice, taking turns. -->
<script lang="ts" module>
  import type { Turn } from '#lib/script.js';

  export interface Line extends Turn {
    id: number;
  }

  let lastId = 0;
  export const toLine = (turn: Turn): Line => ({ ...turn, id: ++lastId });
</script>

<script lang="ts">
  import { tick } from 'svelte';
  import { announce } from '#lib/announce.svelte.js';
  import type { BuiltinVoice, VoiceProfile } from '#lib/api/voices.js';
  import { MAX_TURNS, move, parseScript, removeSpeaker, rotate } from '#lib/script.js';
  import TagChips from './TagChips.svelte';
  import Icon from './ui/Icon.svelte';
  import VoiceSelect from './VoiceSelect.svelte';

  let {
    speakers = $bindable(),
    lines = $bindable(),
    builtin,
    saved,
    modelId,
    maxSpeakers,
    note = '',
    tags = [],
    tagHint = '',
    disabled = false,
  }: {
    /** One voice id per speaker; '' is the model's default. */
    speakers: string[];
    lines: Line[];
    builtin: BuiltinVoice[];
    saved: VoiceProfile[];
    modelId: string;
    maxSpeakers: number;
    note?: string;
    tags?: string[];
    tagHint?: string;
    disabled?: boolean;
  } = $props();

  let pasted = $state('');
  let rotatePasted = $state(false);
  let pasteError = $state('');
  let root = $state<HTMLDivElement>();

  const focus = (selector: string) => root?.querySelector<HTMLElement>(selector)?.focus();

  /** A preset nobody else has, so that new speakers do not sound alike. */
  function nextVoice(taken: string[]) {
    return builtin.find((v) => !taken.includes(v.id))?.id ?? '';
  }

  function grow(count: number) {
    while (speakers.length < count) speakers.push(nextVoice(speakers));
  }

  async function addSpeaker() {
    grow(speakers.length + 1);
    await tick();
    focus(`#speaker-voice-${speakers.length - 1}`);
  }

  async function dropSpeaker(index: number) {
    speakers.splice(index, 1);
    lines = removeSpeaker(lines, index);
    announce(`Speaker ${index + 1} removed`);
    await tick();
    focus(`#speaker-voice-${Math.max(0, index - 1)}`);
  }

  async function addLine() {
    const last = lines.at(-1)?.speaker ?? -1;
    lines.push(toLine({ speaker: (last + 1) % speakers.length, text: '' }));
    await tick();
    focus(`#turn-${lines.at(-1)?.id}`);
  }

  async function removeLine(index: number) {
    lines.splice(index, 1);
    announce(`Turn ${index + 1} removed`);
    await tick();
    const next = lines[Math.max(0, index - 1)];
    focus(next ? `#turn-${next.id}` : '#add-turn');
  }

  async function moveLine(index: number, by: -1 | 1) {
    const { id } = lines[index];
    lines = move(lines, index, by);
    announce(`Turn moved to position ${index + by + 1}`);
    await tick();
    // The button may now be disabled at either end.
    const button = root?.querySelector<HTMLButtonElement>(`[data-move="${id}:${by}"]`);
    if (button && !button.disabled) button.focus();
    else focus(`#turn-${id}`);
  }

  /** The turn last typed in; tags go there. */
  let current = $state(0);

  function insertTag(tag: string) {
    const line = lines.find((l) => l.id === current) ?? lines.at(-1);
    if (!line) return;
    line.text = line.text ? `${line.text} ${tag}` : tag;
    announce(`${tag} added to turn ${lines.indexOf(line) + 1}`);
  }

  function rotateLines() {
    grow(Math.min(2, maxSpeakers));
    lines = rotate(lines, speakers.length).slice(0, MAX_TURNS).map(toLine);
    announce(`Speakers rotated over ${lines.length} turns`);
  }

  function addPasted() {
    pasteError = '';
    try {
      const script = parseScript(pasted, maxSpeakers);
      grow(rotatePasted ? Math.max(script.speakers, Math.min(2, maxSpeakers)) : script.speakers);
      const turns = rotatePasted ? rotate(script.turns, speakers.length) : script.turns;
      const kept = lines.filter((l) => l.text.trim());
      if (kept.length + turns.length > MAX_TURNS) {
        throw new Error(`A script can have at most ${MAX_TURNS} turns`);
      }
      lines = [...kept, ...turns.map(toLine)];
      pasted = '';
      announce(`${turns.length} turns added`);
    } catch (err) {
      pasteError = err instanceof Error ? err.message : 'Could not read the script';
    }
  }
</script>

<div class="space-y-3" bind:this={root}>
  <fieldset class="space-y-2">
    <legend class="label">Speakers</legend>
    {#each speakers as voice, i (i)}
      <div class="flex items-center gap-2">
        <label class="w-20 shrink-0 text-meta text-fg-2" for="speaker-voice-{i}">
          Speaker {i + 1}
        </label>
        <VoiceSelect
          id="speaker-voice-{i}"
          {builtin}
          {saved}
          {modelId}
          {disabled}
          bind:value={() => voice, (v) => (speakers[i] = v)}
        />
        <button
          type="button"
          class="btn btn-ghost btn-icon"
          aria-label="Remove speaker {i + 1}"
          disabled={disabled || speakers.length === 1}
          onclick={() => dropSpeaker(i)}
        >
          <Icon name="x" />
        </button>
      </div>
    {/each}
    <div class="flex flex-wrap items-center gap-2">
      <button
        type="button"
        class="btn-sm"
        disabled={disabled || speakers.length >= maxSpeakers}
        onclick={addSpeaker}
      >
        <Icon name="plus" size={14} /> Add speaker
      </button>
      {#if note}<p class="text-meta text-fg-2">{note}</p>{/if}
    </div>
  </fieldset>

  <details class="space-y-2">
    <summary class="cursor-pointer text-body font-medium">Paste a script or long text</summary>
    <div class="mt-2 space-y-2">
      <textarea
        class="input"
        rows="6"
        aria-label="Script to paste"
        aria-describedby="paste-help"
        bind:value={pasted}
        {disabled}></textarea>
      <p id="paste-help" class="text-meta text-fg-2">
        Lines such as "Ada: Hello" or "[S2] Hello" keep their speakers. Other text becomes one turn
        per paragraph.
      </p>
      <div class="flex flex-wrap items-center justify-between gap-2">
        <label class="flex items-center gap-2 text-meta text-fg-2">
          <input type="checkbox" bind:checked={rotatePasted} {disabled} /> Rotate speakers across paragraphs
        </label>
        <button
          type="button"
          class="btn-sm"
          disabled={disabled || !pasted.trim()}
          onclick={addPasted}
        >
          Add as turns
        </button>
      </div>
      {#if pasteError}<p class="text-meta text-danger-text" role="alert">{pasteError}</p>{/if}
    </div>
  </details>

  <TagChips {tags} hint={tagHint} oninsert={insertTag} />

  <ol class="space-y-2" aria-label="Turns">
    {#each lines as line, i (line.id)}
      <li class="space-y-1">
        <div class="flex items-center gap-2">
          <select
            class="select w-36"
            aria-label="Speaker of turn {i + 1}"
            value={line.speaker}
            onchange={(e) => (line.speaker = Number(e.currentTarget.value))}
            {disabled}
          >
            {#each speakers as _, s (s)}
              <option value={s}>Speaker {s + 1}</option>
            {/each}
          </select>
          <span class="flex-1"></span>
          <button
            type="button"
            class="btn btn-ghost btn-icon"
            aria-label="Move turn {i + 1} up"
            data-move="{line.id}:-1"
            disabled={disabled || i === 0}
            onclick={() => moveLine(i, -1)}
          >
            <Icon name="arrow-up" />
          </button>
          <button
            type="button"
            class="btn btn-ghost btn-icon"
            aria-label="Move turn {i + 1} down"
            data-move="{line.id}:1"
            disabled={disabled || i === lines.length - 1}
            onclick={() => moveLine(i, 1)}
          >
            <Icon name="arrow-down" />
          </button>
          <button
            type="button"
            class="btn btn-ghost btn-icon"
            aria-label="Remove turn {i + 1}"
            disabled={disabled || lines.length === 1}
            onclick={() => removeLine(i)}
          >
            <Icon name="x" />
          </button>
        </div>
        <textarea
          id="turn-{line.id}"
          class="input"
          rows="2"
          aria-label="Turn {i + 1}"
          onfocus={() => (current = line.id)}
          bind:value={line.text}
          {disabled}></textarea>
      </li>
    {/each}
  </ol>
  <div class="flex flex-wrap gap-2">
    <button
      id="add-turn"
      type="button"
      class="btn-sm"
      disabled={disabled || lines.length >= MAX_TURNS}
      onclick={addLine}
    >
      <Icon name="plus" size={14} /> Add turn
    </button>
    <button
      type="button"
      class="btn-sm"
      disabled={disabled || !lines.some((l) => l.text.trim())}
      onclick={rotateLines}
    >
      <Icon name="refresh-cw" size={14} /> Rotate speakers across paragraphs
    </button>
  </div>
</div>
