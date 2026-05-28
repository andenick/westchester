// Minimal observable state store. Will be extended in tasks 1.5c-e with filter + URL-hash sync.
export type LayerKey = 'sidewalks' | 'municipalities';

export interface AppState {
  layers: Record<LayerKey, boolean>;
}

type Listener = (s: AppState) => void;

const DEFAULT_STATE: AppState = {
  layers: { sidewalks: true, municipalities: true },
};

class Store {
  private state: AppState = structuredClone(DEFAULT_STATE);
  private listeners = new Set<Listener>();

  get(): AppState { return this.state; }

  setLayer(key: LayerKey, visible: boolean): void {
    if (this.state.layers[key] === visible) return;
    this.state = { ...this.state, layers: { ...this.state.layers, [key]: visible } };
    this.emit();
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private emit(): void {
    for (const fn of this.listeners) fn(this.state);
  }
}

export const store = new Store();
