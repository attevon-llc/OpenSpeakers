import { SvelteSet } from 'svelte/reactivity';

/** Multi-select for a card gallery. */
export class Selection {
  ids = new SvelteSet<string>();

  get count(): number {
    return this.ids.size;
  }

  has(id: string): boolean {
    return this.ids.has(id);
  }

  toggle(id: string): void {
    if (!this.ids.delete(id)) this.ids.add(id);
  }

  selectAll(ids: string[]): void {
    for (const id of ids) this.ids.add(id);
  }

  /** Drop ids that are no longer listed, so a bulk action never hits a hidden item. */
  keep(listed: string[]): void {
    const visible = new SvelteSet(listed);
    for (const id of this.ids) if (!visible.has(id)) this.ids.delete(id);
  }

  clear(): void {
    this.ids.clear();
  }
}
