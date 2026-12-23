/** The server's request bounds, read once by the layout. */
import { getLimits, type Limits } from '#lib/api/limits.js';

class LimitsStore {
  value = $state.raw<Limits | null>(null);

  async load(): Promise<void> {
    try {
      this.value = await getLimits();
    } catch {
      // Unknown: the pages name no size and the server still refuses a file that is too large.
      this.value = null;
    }
  }
}

export const limitsStore = new LimitsStore();
