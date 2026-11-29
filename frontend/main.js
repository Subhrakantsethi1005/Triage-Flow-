// Intelligence Designed To Evolve - Client Logic & Count-up Controller

document.addEventListener('DOMContentLoaded', () => {
  initStatCounters();
  initMobileMenu();
  initPortalModal();
});

/* -------------------------------------------------------------
   1) STAT COUNTERS (Tabular Count-Up JS)
   ------------------------------------------------------------- */
function initStatCounters() {
  const statElements = document.querySelectorAll('.stat-value[data-target]');
  if (!statElements.length) return;

  const observer = new IntersectionObserver((entries, obs) => {
    entries.forEach(entry => {
      if (entry.isIntersecting) {
        startCounting(entry.target);
        obs.unobserve(entry.target);
      }
    });
  }, { threshold: 0.25 });

  statElements.forEach(el => observer.observe(el));
}

function startCounting(el) {
  const index = parseInt(el.dataset.index || '0', 10);
  const target = parseFloat(el.dataset.target);
  const suffix = el.dataset.suffix || '';
  const decimals = parseInt(el.dataset.decimals || '0', 10);
  
  const startOffset = 480 + index * 90;
  const duration = 1500 + index * 80;

  setTimeout(() => {
    let startTime = null;

    function easeOutCubic(t) {
      return 1 - Math.pow(1 - t, 3);
    }

    function update(timestamp) {
      if (!startTime) startTime = timestamp;
      const elapsed = timestamp - startTime;
      const progress = Math.min(elapsed / duration, 1);
      const easedProgress = easeOutCubic(progress);
      
      const currentValue = easedProgress * target;
      el.textContent = currentValue.toFixed(decimals) + suffix;

      if (progress < 1) {
        requestAnimationFrame(update);
      } else {
        el.textContent = target.toFixed(decimals) + suffix;
      }
    }

    requestAnimationFrame(update);
  }, startOffset);
}

/* -------------------------------------------------------------
   2) MOBILE MENU TOGGLE JS
   ------------------------------------------------------------- */
function initMobileMenu() {
  const burgerBtn = document.getElementById('burger-btn');
  const mobileMenu = document.getElementById('mobile-menu');
  const mobileOverlay = document.getElementById('mobile-overlay');
  
  if (!burgerBtn || !mobileMenu) return;

  function openMenu() {
    document.body.classList.add('menu-open');
    burgerBtn.setAttribute('aria-expanded', 'true');
    mobileMenu.classList.remove('hidden');
    if (mobileOverlay) mobileOverlay.classList.remove('hidden');
  }

  function closeMenu() {
    document.body.classList.remove('menu-open');
    burgerBtn.setAttribute('aria-expanded', 'false');
    mobileMenu.classList.add('hidden');
    if (mobileOverlay) mobileOverlay.classList.add('hidden');
  }

  burgerBtn.addEventListener('click', () => {
    const isOpen = document.body.classList.contains('menu-open');
    if (isOpen) closeMenu();
    else openMenu();
  });

  if (mobileOverlay) {
    mobileOverlay.addEventListener('click', closeMenu);
  }

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeMenu();
  });

  window.addEventListener('resize', () => {
    if (window.innerWidth > 720) {
      closeMenu();
    }
  });

  const mobileLinks = mobileMenu.querySelectorAll('a');
  mobileLinks.forEach(link => {
    link.addEventListener('click', closeMenu);
  });
}

/* -------------------------------------------------------------
   3) HOSPITAL PORTAL LOGIN MODAL
   ------------------------------------------------------------- */
function initPortalModal() {
  const modal = document.getElementById('portal-modal');
  if (!modal) return;

  window.openPortalModal = function() {
    modal.classList.remove('hidden');
  };

  window.closePortalModal = function() {
    modal.classList.add('hidden');
  };

  modal.addEventListener('click', (e) => {
    if (e.target === modal) closePortalModal();
  });
}
