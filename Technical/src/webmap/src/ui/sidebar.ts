import type maplibregl from 'maplibre-gl';
import { renderPopup } from './popup';

const POPUP_CONTAINER_ID = 'sidebar-popup';

// Wire click and hover behavior on the sidewalks-line layer. Clicking a
// segment renders an attribute card into #sidebar-popup (a dedicated child
// of #sidebar) so we don't clobber sibling panels like #layer-toggles.
// Hovering swaps to a pointer cursor so users discover the layer is interactive.
export function initSidebar(map: maplibregl.Map): void {
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) {
    // The host page is responsible for providing #sidebar — if it isn't there
    // we have a structural bug, not a runtime branch worth handling silently.
    throw new Error('#sidebar element not found in DOM');
  }

  // Ensure a dedicated popup container exists; do NOT clobber sibling panels.
  let container = document.getElementById(POPUP_CONTAINER_ID);
  if (!container) {
    container = document.createElement('div');
    container.id = POPUP_CONTAINER_ID;
    sidebar.appendChild(container);
  }

  map.on('click', 'sidewalks-line', (e) => {
    const feature = e.features?.[0];
    if (!feature) return;
    container!.innerHTML = renderPopup(feature.properties ?? {});
    sidebar.classList.add('open');
  });

  map.on('mouseenter', 'sidewalks-line', () => {
    map.getCanvas().style.cursor = 'pointer';
  });
  map.on('mouseleave', 'sidewalks-line', () => {
    map.getCanvas().style.cursor = '';
  });
}
