import type maplibregl from 'maplibre-gl';

// Westchester bounding box for Nominatim viewbox (left,top,right,bottom = lng_min,lat_max,lng_max,lat_min).
const VIEWBOX = '-74.1,41.45,-73.3,40.85';
const NOMINATIM_URL = 'https://nominatim.openstreetmap.org/search';

// Nominatim Usage Policy https://operations.osmfoundation.org/policies/nominatim/:
//   - Identify yourself with a User-Agent OR Referer
//   - Max ~1 req/s; no bulk
// Browsers BLOCK setting the User-Agent header (security restriction), so we
// cannot add it here. The browser sends its own UA plus a Referer header for
// our page automatically — Nominatim accepts Referer as the identification
// fallback. We further respect the policy by:
//   - 300 ms debounce on input
//   - viewbox-bounded queries (bounded=1) so traffic is regional, not global
//   - per-session in-memory cache of normalised queries
//   - limit=5 results per request
const HEADERS: Record<string, string> = {
  'Accept-Language': 'en-US',
};

interface Hit {
  display_name: string;
  lat: string;
  lon: string;
}

const cache = new Map<string, Hit[]>();

async function searchNominatim(q: string): Promise<Hit[]> {
  const key = q.toLowerCase().trim();
  if (!key) return [];
  if (cache.has(key)) return cache.get(key)!;
  const url = new URL(NOMINATIM_URL);
  url.searchParams.set('format', 'json');
  url.searchParams.set('q', q);
  url.searchParams.set('viewbox', VIEWBOX);
  url.searchParams.set('bounded', '1');
  url.searchParams.set('limit', '5');
  url.searchParams.set('addressdetails', '0');
  const res = await fetch(url.toString(), { headers: HEADERS });
  if (!res.ok) return [];
  const hits = (await res.json()) as Hit[];
  cache.set(key, hits);
  return hits;
}

const escapeHtml = (s: string): string =>
  s.replace(
    /[&<>"']/g,
    (c) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!),
  );

export function initSearch(map: maplibregl.Map): void {
  const container = document.getElementById('map');
  if (!container) return;

  const wrap = document.createElement('div');
  wrap.className = 'map-search';
  wrap.innerHTML = `
    <input
      type="search"
      class="map-search-input"
      placeholder="Search address or street..."
      aria-label="Search address or street within Westchester County"
      autocomplete="off"
      spellcheck="false"
    />
    <ul class="map-search-results" role="listbox" aria-label="Search results" hidden></ul>
  `;
  container.appendChild(wrap);

  const input = wrap.querySelector<HTMLInputElement>('.map-search-input')!;
  const list = wrap.querySelector<HTMLUListElement>('.map-search-results')!;

  let debounceTimer: number | undefined;
  let lastReqId = 0;

  const render = (hits: Hit[]): void => {
    if (hits.length === 0) {
      list.hidden = true;
      list.innerHTML = '';
      return;
    }
    list.hidden = false;
    list.innerHTML = hits
      .map(
        (h, i) =>
          `<li role="option" data-lat="${h.lat}" data-lon="${h.lon}" data-i="${i}" tabindex="0">${escapeHtml(h.display_name)}</li>`,
      )
      .join('');
  };

  const flyToHit = (lat: string, lon: string): void => {
    map.flyTo({
      center: [parseFloat(lon), parseFloat(lat)],
      zoom: 16,
      duration: 800,
    });
    list.hidden = true;
    input.blur();
  };

  input.addEventListener('input', () => {
    window.clearTimeout(debounceTimer);
    debounceTimer = window.setTimeout(async () => {
      const q = input.value;
      if (!q.trim()) {
        list.hidden = true;
        list.innerHTML = '';
        return;
      }
      const reqId = ++lastReqId;
      const hits = await searchNominatim(q);
      // Stale-response guard: if a newer request started while we awaited the
      // network, discard this result so we don't paint old hits over new ones.
      if (reqId !== lastReqId) return;
      render(hits);
    }, 300);
  });

  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      const first = list.querySelector<HTMLLIElement>('li');
      if (first) flyToHit(first.dataset.lat!, first.dataset.lon!);
    } else if (e.key === 'Escape') {
      list.hidden = true;
      input.value = '';
    } else if (e.key === 'ArrowDown' && !list.hidden) {
      e.preventDefault();
      list.querySelector<HTMLLIElement>('li')?.focus();
    }
  });

  list.addEventListener('click', (e) => {
    const li = (e.target as HTMLElement).closest('li');
    if (li) flyToHit(li.dataset.lat!, li.dataset.lon!);
  });

  list.addEventListener('keydown', (e) => {
    const target = e.target as HTMLElement;
    if (target.tagName !== 'LI') return;
    if (e.key === 'Enter') {
      e.preventDefault();
      flyToHit(
        (target as HTMLLIElement).dataset.lat!,
        (target as HTMLLIElement).dataset.lon!,
      );
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      (target.nextElementSibling as HTMLElement | null)?.focus();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      const prev = target.previousElementSibling as HTMLElement | null;
      if (prev) prev.focus();
      else input.focus();
    } else if (e.key === 'Escape') {
      list.hidden = true;
      input.focus();
    }
  });

  document.addEventListener('click', (e) => {
    if (!wrap.contains(e.target as Node)) {
      list.hidden = true;
    }
  });
}
