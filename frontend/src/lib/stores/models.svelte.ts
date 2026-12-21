import { errorText } from '$lib/api/client';
import { getModelsStatus, listModels } from '$lib/api/models';
import { mergeStatus, type ModelInfo, type ModelsStatus } from '$lib/models';

class ModelStore {
  list = $state<ModelInfo[]>([]);
  gpu = $state<ModelsStatus['gpu']>(null);
  idleSeconds = $state<number | null>(null);
  loading = $state(true);
  error = $state('');
  #pending: Promise<void> | null = null;

  get active(): ModelInfo[] {
    return this.list.filter((m) => m.state !== 'idle');
  }

  get(id: string): ModelInfo | undefined {
    return this.list.find((m) => m.id === id);
  }

  /** Concurrent callers share one request. */
  refresh(): Promise<void> {
    this.#pending ??= this.#read().finally(() => (this.#pending = null));
    return this.#pending;
  }

  async #read(): Promise<void> {
    try {
      const [list, status] = await Promise.all([
        listModels(),
        getModelsStatus().catch(() => null),
      ]);
      this.list = mergeStatus(list, status);
      this.gpu = status?.gpu ?? null;
      this.idleSeconds = status?.idle_unload_seconds ?? null;
      this.error = '';
    } catch (err) {
      this.error = errorText(err);
    } finally {
      this.loading = false;
    }
  }

  /** Polls while the tab is visible; returns the stop function. */
  watch(intervalMs = 4000): () => void {
    void this.refresh();
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') void this.refresh();
    }, intervalMs);
    return () => clearInterval(timer);
  }
}

export const modelStore = new ModelStore();
