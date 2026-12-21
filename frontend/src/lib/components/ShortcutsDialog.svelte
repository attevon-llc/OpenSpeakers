<!-- Opened with "?" anywhere outside a text field. -->
<script lang="ts">
  import Modal from './Modal.svelte';

  let open = $state(false);

  const SHORTCUTS = [
    ['Ctrl+Enter', 'Generate speech'],
    ['Left, Right', 'Seek in the focused player'],
    ['?', 'Show this list'],
    ['Esc', 'Close a dialog'],
  ];

  function onkeydown(e: KeyboardEvent) {
    const target = e.target as HTMLElement;
    if (e.key !== '?' || e.ctrlKey || e.metaKey || e.altKey) return;
    if (target.closest('input, textarea, select, [contenteditable]')) return;
    open = true;
  }
</script>

<svelte:window {onkeydown} />

{#if open}
  <Modal title="Keyboard shortcuts" onclose={() => (open = false)}>
    <dl class="space-y-2">
      {#each SHORTCUTS as [key, action] (key)}
        <div class="flex justify-between gap-3">
          <dt><kbd class="chip">{key}</kbd></dt>
          <dd class="text-body text-fg-2">{action}</dd>
        </div>
      {/each}
    </dl>
  </Modal>
{/if}
