<script lang="ts">
  import type { ReferenceTextStatus } from '#lib/api/voices.js';

  let { status }: { status: ReferenceTextStatus } = $props();

  const LOOK = {
    pending: ['chip-warn', 'Transcribing'],
    ready: ['chip-success', 'Transcript ready'],
    manual: ['chip-success', 'Transcript edited'],
    failed: ['chip-danger', 'Needs transcript'],
  };
</script>

<span class="chip {LOOK[status][0]}">{LOOK[status][1]}</span>
