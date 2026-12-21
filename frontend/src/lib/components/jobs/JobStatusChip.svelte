<script lang="ts">
  import type { JobStatus } from '#lib/api/tts.js';

  let { status }: { status: JobStatus } = $props();

  const LOOK = {
    pending: ['', 'Queued'],
    running: ['chip-warn', 'Running'],
    complete: ['chip-success', 'Done'],
    failed: ['chip-danger', 'Failed'],
    cancelled: ['', 'Cancelled'],
  };
</script>

<span class="chip {LOOK[status][0]}">{LOOK[status][1]}</span>
