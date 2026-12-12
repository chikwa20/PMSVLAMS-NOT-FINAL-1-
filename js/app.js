// Compatibility helpers for the public landing page. Operational records and
// authenticated sessions are served by the Flask/SQLite application.
function getSession() {
  return null;
}

function dashboardFor() {
  return '/portal';
}

function initAccountMenu() {
  const trigger = document.getElementById('profileMenuTrigger');
  const menu = document.getElementById('profileDropdownMenu');
  if (!trigger || !menu) return;

  const setOpen = (open) => {
    menu.hidden = !open;
    trigger.setAttribute('aria-expanded', String(open));
  };
  trigger.setAttribute('aria-haspopup', 'menu');
  trigger.setAttribute('aria-expanded', 'false');
  trigger.addEventListener('click', () => setOpen(menu.hidden));
  menu.querySelector('[data-account-signout]')?.addEventListener('click', () => window.logout());
  document.addEventListener('click', (event) => {
    if (!event.target.closest('.profile-menu-wrap')) setOpen(false);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !menu.hidden) {
      setOpen(false);
      trigger.focus();
    }
  });
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initAccountMenu);
else initAccountMenu();

window.logout = async function () {
  try { await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' }); }
  finally { location.replace('/html/login.html'); }
};
