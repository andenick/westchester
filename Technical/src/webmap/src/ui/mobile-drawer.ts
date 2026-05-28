// Task 1.8 — Mobile bottom-drawer sidebar.
//
// On small viewports the sidebar already moves to a bottom row (see the
// @media (max-width: 768px) block in styles/main.css). This module adds a
// drag-handle button that toggles a `collapsed` class so the user can shrink
// the drawer to a 48px summary bar and reclaim map real estate, then expand
// again with another tap. Desktop hides the handle entirely via CSS, so the
// inserted DOM is harmless at >768px widths.
export function initMobileDrawer(): void {
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;

  const handle = document.createElement('button');
  handle.id = 'sidebar-handle';
  handle.type = 'button';
  handle.setAttribute('aria-label', 'Toggle drawer');
  handle.setAttribute('aria-expanded', 'true');
  handle.textContent = 'Layers & filters';
  sidebar.insertBefore(handle, sidebar.firstChild);

  handle.addEventListener('click', () => {
    const collapsed = sidebar.classList.toggle('collapsed');
    handle.setAttribute('aria-expanded', String(!collapsed));
  });
}
