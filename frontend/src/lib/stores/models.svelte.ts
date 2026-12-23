import { errorText } from '#lib/api/client.js';
import { getModelsStatus, listModels } from '#lib/api/models.js';
import { mergeStatus, type ModelInfo, type ModelsStatus } from '#lib/models.js';

class ModelStore {
  /** Every model, disabled ones too. */
  all = $state<ModelInfo[]>([]);
  gpu = $state<ModelsStatus['gpu'] | null>(null);
  idleSeconds = $state<number | null>(null);
  loading = $state(true);
  error = $state('');
  #pending: Promise<void> | null = null;

  /** The models that take work. */
  get list(): ModelInfo[] {
    return this.all.filter((m) => m.enabled);
  }

  get active(): ModelInfo[] {
    return this.list.filter((m) => m.state !== 'idle' && m.state !== 'offline');
  }

  get(id: string): ModelInfo | undefined {
    return this.all.find((m) => m.id === id);
  }

  /** Concurrent callers share one request. */
  refresh(): Promise<void> {
    this.#pending ??= this.#read().finally(() => (this.#pending = null));
    return this.#pending;
  }

  /** After a settings change, which the list itself reflects. */
  async reload(): Promise<void> {
    await this.#pending;
    this.all = [];
    await this.refresh();
  }

  /** The list changes only with settings, so it is read once; polling needs only the status. */
  async #read(): Promise<void> {
    try {
      const [list, status] = await Promise.all([
        this.all.length ? this.all : listModels(),
        getModelsStatus(),
      ]);
      this.all = mergeStatus(list, status);
      this.gpu = status.gpu;
      this.idleSeconds = status.idle_unload_seconds;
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
