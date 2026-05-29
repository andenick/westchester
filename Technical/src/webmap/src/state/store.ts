// Minimal observable state store. Filter state added in task 1.5c;
// coverageType added in task 1.5d; URL-hash sync will follow in task 1.5e.
export type LayerKey = 'sidewalks' | 'municipalities';
export type CoverageType = 'none' | 'one_side' | 'both_sides';

// Overlay state (Task 3.E1). Only ONE choropleth may be visible at a time
// (radio-style), while destinations + crashes are independent checkboxes.
export type ChoroplethKey =
  | 'none'
  | 'demographics'
  | 'svi'
  | 'cejst'
  | 'hudlmi'
  | 'priority';

export interface OverlayState {
  choropleth: ChoroplethKey;
  demographicVar: string; // active variable for the demographics choropleth
  destinations: { schools: boolean; metronorth: boolean; parks: boolean; beeline: boolean };
  crashes: boolean;
  opacity: number; // fill-opacity applied to the active choropleth (0.2-0.9)
  // Network-analysis overlays (Task 4.B): sidewalk connectivity islands +
  // Metro-North transit walksheds. Independent on/off toggles, both hidden by
  // default. Synced to the hash as `an=islands,walksheds`.
  analysis: { islands: boolean; walksheds: boolean };
}

export type DestinationKey = keyof OverlayState['destinations'];
export type AnalysisKey = keyof OverlayState['analysis'];

export interface AppState {
  layers: Record<LayerKey, boolean>;
  filters: {
    municipality: string | null;       // null = "All"
    coverageType: CoverageType | null; // null = "All"
  };
  overlays: OverlayState;
}

type Listener = (s: AppState) => void;

const DEFAULT_STATE: AppState = {
  layers: { sidewalks: true, municipalities: true },
  filters: { municipality: null, coverageType: null },
  overlays: {
    choropleth: 'none',
    demographicVar: 'pct_poverty',
    destinations: { schools: false, metronorth: false, parks: false, beeline: false },
    crashes: false,
    opacity: 0.7,
    analysis: { islands: false, walksheds: false },
  },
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

  setCoverageType(c: CoverageType | null): void {
    if (this.state.filters.coverageType === c) return;
    this.state = {
      ...this.state,
      filters: { ...this.state.filters, coverageType: c },
    };
    this.emit();
  }

  setChoropleth(c: ChoroplethKey): void {
    if (this.state.overlays.choropleth === c) return;
    this.state = {
      ...this.state,
      overlays: { ...this.state.overlays, choropleth: c },
    };
    this.emit();
  }

  setDemographicVar(varName: string): void {
    if (this.state.overlays.demographicVar === varName) return;
    this.state = {
      ...this.state,
      overlays: { ...this.state.overlays, demographicVar: varName },
    };
    this.emit();
  }

  setDestination(key: DestinationKey, on: boolean): void {
    if (this.state.overlays.destinations[key] === on) return;
    this.state = {
      ...this.state,
      overlays: {
        ...this.state.overlays,
        destinations: { ...this.state.overlays.destinations, [key]: on },
      },
    };
    this.emit();
  }

  setCrashes(on: boolean): void {
    if (this.state.overlays.crashes === on) return;
    this.state = {
      ...this.state,
      overlays: { ...this.state.overlays, crashes: on },
    };
    this.emit();
  }

  setAnalysis(key: AnalysisKey, on: boolean): void {
    if (this.state.overlays.analysis[key] === on) return;
    this.state = {
      ...this.state,
      overlays: {
        ...this.state.overlays,
        analysis: { ...this.state.overlays.analysis, [key]: on },
      },
    };
    this.emit();
  }

  setOpacity(opacity: number): void {
    const clamped = Math.min(0.9, Math.max(0.2, opacity));
    if (this.state.overlays.opacity === clamped) return;
    this.state = {
      ...this.state,
      overlays: { ...this.state.overlays, opacity: clamped },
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
