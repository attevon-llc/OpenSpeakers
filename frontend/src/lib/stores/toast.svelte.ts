import { announce } from '#lib/announce.svelte.js';

export type ToastKind = 'success' | 'error' | 'info';

let nextId = 0;

class ToastStore {
  items = $state<{ id: number; kind: ToastKind; text: string }[]>([]);

  #push(kind: ToastKind, text: string): void {
    const id = ++nextId;
    this.items = [...this.items, { id, kind, text }];
    announce(text);
    setTimeout(() => this.dismiss(id), kind === 'error' ? 8000 : 4000);
  }

  dismiss(id: number): void {
    this.items = this.items.filter((t) => t.id !== id);
  }

  success = (text: string) => this.#push('success', text);
  error = (text: string) => this.#push('error', text);
  info = (text: string) => this.#push('info', text);
}

export const toast = new ToastStore();
