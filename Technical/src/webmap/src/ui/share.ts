// Task 1.7 — Share-via-link button.
//
// The full app state (viewport via MapLibre `hash: true`, plus layers/muni/cov
// via writeHash in src/state/hash.ts) lives in location.hash, so a "share"
// action is simply "copy the current URL to clipboard". We use the async
// Clipboard API with a textarea + execCommand('copy') fallback for insecure
// contexts (older browsers, http file:// previews) and surface a short toast.
export function initShare(): void {
  const nav = document.querySelector('#topbar nav');
  if (!nav) return;

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'share-btn';
  btn.textContent = 'Share';
  btn.setAttribute('aria-label', 'Copy current map view as a shareable link');
  nav.appendChild(btn);

  let toast: HTMLDivElement | null = null;
  const showToast = (text: string) => {
    if (!toast) {
      toast = document.createElement('div');
      toast.className = 'share-toast';
      toast.setAttribute('role', 'status');
      toast.setAttribute('aria-live', 'polite');
      document.body.appendChild(toast);
    }
    toast.textContent = text;
    toast.classList.add('show');
    window.setTimeout(() => toast?.classList.remove('show'), 2500);
  };

  btn.addEventListener('click', async () => {
    const url = location.href;
    try {
      await navigator.clipboard.writeText(url);
      showToast('Link copied');
    } catch {
      // Fallback for older browsers / restricted contexts: select via textarea
      const ta = document.createElement('textarea');
      ta.value = url;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand('copy');
        showToast('Link copied');
      } catch {
        showToast('Copy failed');
      }
      document.body.removeChild(ta);
    }
  });
}
