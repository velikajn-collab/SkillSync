/**
 * SkillSync - Interactive Client-Side Utilities
 */

/**
 * Syncs password input visibility, toggle button ARIA attributes, and eye icon state.
 */
function setPasswordVisibility(input, button, isVisible) {
  if (!input || !button) return;
  const visible = Boolean(isVisible);
  input.type = visible ? 'text' : 'password';
  button.setAttribute('aria-label', visible ? 'Hide password' : 'Show password');
  button.setAttribute('aria-pressed', String(visible));

  const icon = typeof button.querySelector === 'function' ? button.querySelector('i') : null;
  if (icon && icon.classList) {
    icon.classList.toggle('bi-eye', !visible);
    icon.classList.toggle('bi-eye-slash', visible);
    icon.setAttribute('aria-hidden', 'true');
  }
}

/**
 * Finds the toggle button paired with a marked password input.
 */
function findPasswordToggleButton(input, root) {
  const wrapper = typeof input.closest === 'function' ? input.closest('.password-field-wrapper') : null;
  if (wrapper && typeof wrapper.querySelector === 'function') {
    const wrappedBtn = wrapper.querySelector('[data-password-toggle-btn], .password-toggle-btn');
    if (wrappedBtn) return wrappedBtn;
  }

  const targetId = input.id || (typeof input.getAttribute === 'function' ? input.getAttribute('id') : '');
  if (!targetId) return null;

  const searchRoot = root && typeof root.querySelector === 'function' ? root : document;
  if (typeof searchRoot.querySelector !== 'function') return null;

  return searchRoot.querySelector(
    `[data-password-toggle-btn][data-target="${targetId}"], .password-toggle-btn[data-target="${targetId}"]`
  );
}

/**
 * Initializes accessible show/hide toggles for password fields within root.
 * Safe to invoke repeatedly (including inside dynamic Bootstrap modals) without duplicate listeners.
 */
function initPasswordToggles(root = document) {
  if (!root || typeof root.querySelectorAll !== 'function') return [];

  const inputs = Array.from(root.querySelectorAll('input[data-password-toggle]'));
  const initialized = [];

  inputs.forEach((input) => {
    const button = findPasswordToggleButton(input, root);
    if (!button) return;

    if (typeof button.getAttribute === 'function' && button.getAttribute('data-password-toggle-bound') === 'true') {
      return;
    }

    if (typeof button.setAttribute === 'function') {
      button.setAttribute('data-password-toggle-bound', 'true');
    }
    setPasswordVisibility(input, button, false);

    button.addEventListener('click', (event) => {
      if (event && typeof event.preventDefault === 'function') {
        event.preventDefault();
      }

      const willShow = input.type === 'password';
      const currentValue = input.value;
      const selStart = typeof input.selectionStart === 'number' ? input.selectionStart : null;
      const selEnd = typeof input.selectionEnd === 'number' ? input.selectionEnd : null;
      const activeBefore = typeof document !== 'undefined' ? document.activeElement : null;

      setPasswordVisibility(input, button, willShow);

      if (input.value !== currentValue) {
        input.value = currentValue;
      }

      if (selStart !== null && selEnd !== null && typeof input.setSelectionRange === 'function') {
        try {
          input.setSelectionRange(selStart, selEnd);
          if (activeBefore && activeBefore !== document.activeElement && typeof activeBefore.focus === 'function') {
            activeBefore.focus();
          }
        } catch (err) {}
      }
    });

    initialized.push({ input, button });
  });

  return initialized;
}

if (typeof window !== 'undefined') {
  window.SkillSyncPasswordToggle = { init: initPasswordToggles };
}

document.addEventListener('DOMContentLoaded', () => {
  // 1. Desktop Sidebar Collapse / Expand & Tooltip Management
  const SIDEBAR_STORAGE_KEY = 'skillsync_sidebar_collapsed';
  const sidebarToggleBtn = document.getElementById('sidebarToggleBtn');
  const tooltipElements = Array.from(document.querySelectorAll('[data-sidebar-tooltip]'));
  const sidebarTooltipInstances = [];

  if (typeof bootstrap !== 'undefined' && bootstrap.Tooltip) {
    tooltipElements.forEach((el) => {
      const label = el.getAttribute('data-sidebar-tooltip') || '';
      const instance = new bootstrap.Tooltip(el, {
        title: label,
        trigger: 'hover focus',
        container: 'body'
      });
      sidebarTooltipInstances.push({ el, instance });
    });
  }

  const syncSidebarState = (isCollapsed) => {
    document.documentElement.classList.toggle('sidebar-collapsed', isCollapsed);

    if (sidebarToggleBtn) {
      const toggleLabel = isCollapsed ? 'Expand sidebar' : 'Collapse sidebar';
      sidebarToggleBtn.setAttribute('aria-expanded', String(!isCollapsed));
      sidebarToggleBtn.setAttribute('aria-label', toggleLabel);
      sidebarToggleBtn.setAttribute('data-sidebar-tooltip', toggleLabel);
    }

    sidebarTooltipInstances.forEach(({ el, instance }) => {
      const nextTitle = el.getAttribute('data-sidebar-tooltip') || '';
      if (typeof instance.setContent === 'function') {
        instance.setContent({ '.tooltip-inner': nextTitle });
      }
      if (isCollapsed) {
        instance.enable();
      } else {
        instance.hide();
        instance.disable();
      }
    });
  };

  let initialCollapsed = false;
  try {
    initialCollapsed = localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'true';
  } catch (e) {
    initialCollapsed = document.documentElement.classList.contains('sidebar-collapsed');
  }
  syncSidebarState(initialCollapsed);

  if (sidebarToggleBtn) {
    sidebarToggleBtn.addEventListener('click', () => {
      const nextCollapsed = !document.documentElement.classList.contains('sidebar-collapsed');
      syncSidebarState(nextCollapsed);
      try {
        localStorage.setItem(SIDEBAR_STORAGE_KEY, String(nextCollapsed));
      } catch (e) {}
    });
  }

  // 2. Close Mobile Offcanvas Automatically on Navigation Item Selection
  const mobileOffcanvasEl = document.getElementById('mobileSidebarOffcanvas');
  if (mobileOffcanvasEl && typeof bootstrap !== 'undefined' && bootstrap.Offcanvas) {
    const mobileLinks = mobileOffcanvasEl.querySelectorAll('.mobile-sidebar-link');
    mobileLinks.forEach((link) => {
      link.addEventListener('click', () => {
        const offcanvasInstance = bootstrap.Offcanvas.getInstance(mobileOffcanvasEl);
        if (offcanvasInstance) {
          offcanvasInstance.hide();
        }
      });
    });
  }

  // 3. Shared accessible password visibility toggle
  initPasswordToggles(document);

  document.addEventListener('shown.bs.modal', (event) => {
    if (event && event.target) {
      initPasswordToggles(event.target);
    }
  });

  document.addEventListener('hidden.bs.modal', (event) => {
    if (!event || !event.target || typeof event.target.querySelectorAll !== 'function') return;
    event.target.querySelectorAll('input[data-password-toggle]').forEach((input) => {
      const button = findPasswordToggleButton(input, event.target);
      if (button) {
        setPasswordVisibility(input, button, false);
      }
    });
  });

  // 4. Auto-dismiss flash alerts after 5 seconds
  const autoDismissAlerts = document.querySelectorAll('.alert-dismissible');
  autoDismissAlerts.forEach((alertEl) => {
    setTimeout(() => {
      if (typeof bootstrap !== 'undefined' && bootstrap.Alert) {
        const bsAlert = bootstrap.Alert.getOrCreateInstance(alertEl);
        if (bsAlert) {
          bsAlert.close();
        }
      }
    }, 5000);
  });

  // 5. Instant client-side validation for password match (if register form present)
  const registerForm = document.getElementById('registerForm');
  if (registerForm) {
    const passwordInput = document.getElementById('password');
    const confirmInput = document.getElementById('confirm_password');
    const matchMessage = document.getElementById('passwordMatchFeedback');

    const checkMatch = () => {
      if (!confirmInput.value) {
        if (matchMessage) matchMessage.textContent = '';
        return;
      }
      if (passwordInput.value === confirmInput.value) {
        if (matchMessage) {
          matchMessage.textContent = 'Passwords match';
          matchMessage.className = 'form-text text-success small';
        }
      } else {
        if (matchMessage) {
          matchMessage.textContent = 'Passwords do not match';
          matchMessage.className = 'form-text text-danger small';
        }
      }
    };

    if (passwordInput && confirmInput) {
      passwordInput.addEventListener('input', checkMatch);
      confirmInput.addEventListener('input', checkMatch);
    }
  }

  // 6. Action button loading states for recalculate, regenerate, and refresh forms
  const attachLoadingState = (buttonId, loadingText) => {
    const btn = document.getElementById(buttonId);
    if (!btn) return;
    const parentForm = btn.closest('form');
    if (!parentForm) return;
    parentForm.addEventListener('submit', () => {
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span> ${loadingText}`;
    });
  };

  attachLoadingState('recalculateBtn', 'Refreshing...');
  attachLoadingState('regenerateRoadmapBtn', 'Updating...');
  attachLoadingState('refreshRecsBtn', 'Refreshing...');

  // 7. Reset & destructive confirmation forms loading/disabled state
  document.querySelectorAll('form[data-reset-form]').forEach((form) => {
    form.addEventListener('submit', (e) => {
      if (form.dataset.submitting === 'true') {
        e.preventDefault();
        return;
      }
      form.dataset.submitting = 'true';
      const submitBtn = form.querySelector('button[type="submit"]');
      const loadingText = form.getAttribute('data-loading-text') || 'Processing...';
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = `<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span> ${loadingText}`;
      }
      const modal = form.closest('.modal');
      if (modal) {
        modal.querySelectorAll('button[data-bs-dismiss="modal"]').forEach((btn) => {
          btn.disabled = true;
        });
      }
    });
  });

  // 8. Prevent clicking locked workflow steps in sidebar or stepper
  document.querySelectorAll('[data-locked="true"], .is-locked').forEach((el) => {
    el.addEventListener('click', (e) => {
      e.preventDefault();
    });
  });

  // 9. Initialize generic Bootstrap tooltips if any
  if (typeof bootstrap !== 'undefined' && bootstrap.Tooltip) {
    const tooltipTriggerList = Array.from(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    tooltipTriggerList.forEach((tooltipTriggerEl) => new bootstrap.Tooltip(tooltipTriggerEl));
  }

  // 10. Consolidated App-Wide Theme Selector & System Preference Listener
  const themeApi = window.SkillSyncTheme;
  const themeButtons = Array.from(document.querySelectorAll('[data-theme-choice]'));

  const syncThemeSelectorUI = () => {
    if (!themeApi || !themeButtons.length) return;
    const activePref = themeApi.getPreference();
    themeButtons.forEach((btn) => {
      const choice = btn.getAttribute('data-theme-choice');
      const isSelected = choice === activePref;
      btn.classList.toggle('is-selected', isSelected);
      btn.setAttribute('aria-checked', String(isSelected));
    });
  };

  if (themeApi) {
    syncThemeSelectorUI();

    themeButtons.forEach((btn) => {
      btn.addEventListener('click', () => {
        const choice = btn.getAttribute('data-theme-choice') || 'system';
        themeApi.setPreference(choice);
        syncThemeSelectorUI();
      });
    });

    if (window.matchMedia) {
      const colorSchemeQuery = window.matchMedia('(prefers-color-scheme: dark)');
      const handleSystemThemeChange = () => {
        if (themeApi.getPreference() === 'system') {
          themeApi.applyTheme('system');
        }
      };
      if (typeof colorSchemeQuery.addEventListener === 'function') {
        colorSchemeQuery.addEventListener('change', handleSystemThemeChange);
      } else if (typeof colorSchemeQuery.addListener === 'function') {
        colorSchemeQuery.addListener(handleSystemThemeChange);
      }
    }
  }
});
