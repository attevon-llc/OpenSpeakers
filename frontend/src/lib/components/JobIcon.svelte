<!-- The tinted square that stands for a model's job. -->
<script lang="ts">
  import { JOBS, type JobKey } from '#lib/modelJobs.js';
  import Icon from './ui/Icon.svelte';

  let { job }: { job: JobKey } = $props();
</script>

<span class="flex size-9 shrink-0 items-center justify-center rounded-control {JOBS[job].tint}">
  <Icon name={JOBS[job].icon} size={18} />
</span>
