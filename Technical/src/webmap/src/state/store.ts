// Minimal observable state store. Filter state added in task 1.5c;
// URL-hash sync will follow in task 1.5e.
export type LayerKey = 'sidewalks' | 'municipalities';

export interface AppState {
  layers: Record<LayerKey, boolean>;
  filters: {
    municipality: string | null; // null = "All"
  };
}

type Listener = (s: AppState) => void;

const DEFAULT_STATE: AppState = {
  layers: { sidewalks: true, municipalities: true },
  filters: { municipality: null },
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

  setMunicipality(name: string | null): void {
    if (this.state.filters.municipality === name) return;
    this.state = {
      ...this.state,
      filters: { ...this.state.filters, municipality: name },
    };
    this.emit();
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    return () => { this.listeners.delete(fn); };
  }

  private emit(): void {
    for (const fn of this.listeners) fn(this.state);
  }
}

export const store = new Store();
