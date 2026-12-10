/**
 * SkillSync - Redesigned 4-Section Profile Workspace
 */
document.addEventListener('DOMContentLoaded', () => {
  const workspace = document.getElementById('profileWorkspace');
  if (!workspace) return;

  const SECTIONS = ['basics', 'education', 'skills', 'projects'];
  const PROFICIENCY_LEVELS = ['Beginner', 'Intermediate', 'Advanced'];
  const MAX_UPLOAD_MB = Number(workspace.dataset.maxUploadMb || 16);
  const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;
  const getCsrfToken = () => {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') || '' : '';
  };

  // Hydrate initial state from server-rendered JSON
  let initialData = {
    skills: [],
    projects: [],
    experience: [],
    certifications: [],
    pendingSkills: []
  };
  const dataScript = document.getElementById('profileInitialData');
  if (dataScript) {
    try {
      initialData = Object.assign(initialData, JSON.parse(dataScript.textContent || '{}'));
    } catch (e) {
      console.error('Failed to parse initial profile data:', e);
    }
  }

  let activeSection = SECTIONS.includes(workspace.dataset.activeSection)
    ? workspace.dataset.activeSection
    : 'basics';

  let skillsState = Array.isArray(initialData.skills)
    ? initialData.skills.map((item) => ({
        name: String(item.name || '').trim(),
        proficiency: PROFICIENCY_LEVELS.includes(item.proficiency) ? item.proficiency : 'Intermediate'
      })).filter((s) => s.name)
    : [];

  let projectsState = Array.isArray(initialData.projects) ? initialData.projects.slice() : [];
  let experienceState = Array.isArray(initialData.experience) ? initialData.experience.slice() : [];
  let certsState = Array.isArray(initialData.certifications) ? initialData.certifications.slice() : [];
  let pendingExtractedSkills = Array.isArray(initialData.pendingSkills) ? initialData.pendingSkills.slice() : [];

  // DOM References
  const profileForm = document.getElementById('profileForm');
  const activeSectionHidden = document.getElementById('activeSectionHidden');
  const stepButtons = Array.from(document.querySelectorAll('.profile-step-btn'));
  const sectionPanes = Array.from(document.querySelectorAll('.profile-section-pane'));
  const backToDashboardLink = document.getElementById('backToDashboardLink');
  const sectionBackBtn = document.getElementById('sectionBackBtn');
  const sectionNextBtn = document.getElementById('sectionNextBtn');
  const saveAndContinueBtn = document.getElementById('saveAndContinueBtn');

  // Basics & Education inputs (for stepper completion & completeness preview)
  const fullNameInput = document.getElementById('full_name');
  const educationLevelInput = document.getElementById('education_level');
  const specializationInput = document.getElementById('specialization');
  const institutionInput = document.getElementById('institution');
  const graduationYearInput = document.getElementById('graduation_year');

  // Completeness UI
  const completenessValueEl = document.getElementById('profileCompletenessValue');
  const completenessBarEl = document.getElementById('profileCompletenessBar');

  // Skills DOM
  const skillsContainer = document.getElementById('confirmedSkillsList');
  const newSkillInput = document.getElementById('newSkillInput');
  const newSkillProficiency = document.getElementById('newSkillProficiency');
  const addNewSkillBtn = document.getElementById('addNewSkillBtn');
  const skillsJsonHidden = document.getElementById('skillsJsonHidden');
  const skillProficienciesHidden = document.getElementById('skillProficienciesHidden');
  const confirmedCountBadge = document.getElementById('confirmedSkillsCount');
  const skillsMinAlert = document.getElementById('skillsMinAlert');
  const skillsMinAlertText = document.getElementById('skillsMinAlertText');

  // Checklist DOM
  const checklistSkillsRow = document.getElementById('checklistSkills');
  const checklistProjectRow = document.getElementById('checklistProject');
  const checklistCertRow = document.getElementById('checklistCertificate');

  // Helper: normalize proficiency class
  const proficiencyClass = (level) => {
    const lower = String(level || 'Intermediate').toLowerCase();
    if (lower === 'beginner') return 'level-beginner';
    if (lower === 'advanced') return 'level-advanced';
    return 'level-intermediate';
  };

  const hasSkillCaseInsensitive = (skillName) => {
    const key = skillName.trim().toLowerCase();
    return skillsState.some((s) => s.name.toLowerCase() === key);
  };

  // ==================== Stepper & Section Navigation ====================
  const isSectionCompleted = (sectionKey) => {
    if (sectionKey === 'basics') {
      return Boolean(fullNameInput && fullNameInput.value.trim().length > 0);
    }
    if (sectionKey === 'education') {
      return Boolean(
        (educationLevelInput && educationLevelInput.value.trim()) ||
        (institutionInput && institutionInput.value.trim()) ||
        (specializationInput && specializationInput.value.trim()) ||
        (graduationYearInput && graduationYearInput.value.trim())
      );
    }
    if (sectionKey === 'skills') {
      return skillsState.length >= 3;
    }
    if (sectionKey === 'projects') {
      return projectsState.length > 0 || experienceState.length > 0 || certsState.length > 0;
    }
    return false;
  };

  const updateStepperUI = () => {
    stepButtons.forEach((btn, idx) => {
      const key = btn.dataset.section;
      const isCurrent = key === activeSection;
      const isDone = isSectionCompleted(key);

      btn.classList.toggle('is-current', isCurrent);
      btn.classList.toggle('is-completed', isDone);
      btn.setAttribute('aria-selected', String(isCurrent));

      const numBadge = btn.querySelector('.profile-step-num');
      if (numBadge) {
        if (isDone && !isCurrent) {
          numBadge.innerHTML = '<i class="bi bi-check-lg" aria-hidden="true"></i>';
        } else {
          numBadge.textContent = String(idx + 1);
        }
      }
    });

    const currentIdx = SECTIONS.indexOf(activeSection);
    if (backToDashboardLink && sectionBackBtn) {
      if (currentIdx <= 0) {
        backToDashboardLink.classList.remove('d-none');
        sectionBackBtn.classList.add('d-none');
      } else {
        backToDashboardLink.classList.add('d-none');
        sectionBackBtn.classList.remove('d-none');
      }
    }

    if (sectionNextBtn && saveAndContinueBtn) {
      if (currentIdx >= SECTIONS.length - 1) {
        sectionNextBtn.classList.add('d-none');
        saveAndContinueBtn.classList.remove('d-none');
      } else {
        sectionNextBtn.classList.remove('d-none');
        saveAndContinueBtn.classList.add('d-none');
      }
    }
  };

  const showSection = (sectionKey, scrollTop = false) => {
    if (!SECTIONS.includes(sectionKey)) return;
    activeSection = sectionKey;
    if (activeSectionHidden) activeSectionHidden.value = sectionKey;

    sectionPanes.forEach((pane) => {
      pane.classList.toggle('d-none', pane.dataset.section !== sectionKey);
    });

    updateStepperUI();

    try {
      const url = new URL(window.location.href);
      url.searchParams.set('section', sectionKey);
      window.history.replaceState({}, '', url.toString());
    } catch (e) {}

    if (scrollTop) {
      workspace.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  stepButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      showSection(btn.dataset.section, false);
    });
  });

  if (sectionBackBtn) {
    sectionBackBtn.addEventListener('click', () => {
      const idx = SECTIONS.indexOf(activeSection);
      if (idx > 0) showSection(SECTIONS[idx - 1], true);
    });
  }

  if (sectionNextBtn) {
    sectionNextBtn.addEventListener('click', () => {
      const idx = SECTIONS.indexOf(activeSection);
      if (idx < SECTIONS.length - 1) showSection(SECTIONS[idx + 1], true);
    });
  }

  [fullNameInput, educationLevelInput, specializationInput, institutionInput, graduationYearInput]
    .filter(Boolean)
    .forEach((el) => {
      el.addEventListener('input', () => {
        updateStepperUI();
        updateCompletenessUI();
      });
    });

  // ==================== Checklist & Completeness UI ====================
  const updateChecklistRow = (rowEl, isComplete, statusLabel) => {
    if (!rowEl) return;
    const icon = rowEl.querySelector('.checklist-icon');
    const badge = rowEl.querySelector('.checklist-status');
    if (icon) {
      icon.className = isComplete
        ? 'bi bi-check-circle-fill text-success checklist-icon'
        : 'bi bi-circle text-muted checklist-icon';
    }
    if (badge) {
      badge.textContent = statusLabel;
      badge.className = isComplete
        ? 'small fw-semibold text-success checklist-status'
        : 'small text-muted checklist-status';
    }
  };

  const updateChecklistUI = () => {
    updateChecklistRow(
      checklistSkillsRow,
      skillsState.length > 0,
      skillsState.length > 0 ? `${skillsState.length} added` : 'Incomplete'
    );
    updateChecklistRow(
      checklistProjectRow,
      projectsState.length > 0,
      projectsState.length > 0 ? `${projectsState.length} added` : 'Incomplete'
    );
    updateChecklistRow(
      checklistCertRow,
      certsState.length > 0,
      certsState.length > 0 ? `${certsState.length} added` : 'Incomplete'
    );
  };

  const updateCompletenessUI = () => {
    let score = 0;
    if (
      educationLevelInput &&
      educationLevelInput.value.trim() &&
      institutionInput &&
      institutionInput.value.trim()
    ) {
      score += 25;
    }
    if (skillsState.length >= 5) score += 30;
    else if (skillsState.length > 0) score += 15;
    if (projectsState.length > 0) score += 20;
    if (experienceState.length > 0) score += 15;
    if (certsState.length > 0) score += 10;
    score = Math.min(score, 100);

    if (completenessValueEl) completenessValueEl.textContent = `${score}%`;
    if (completenessBarEl) {
      completenessBarEl.style.width = `${score}%`;
      completenessBarEl.setAttribute('aria-valuenow', String(score));
    }
  };

  // ==================== Skills & Proficiency Management ====================
  const syncSkillsHiddenInputs = () => {
    if (skillsJsonHidden) {
      skillsJsonHidden.value = JSON.stringify(skillsState.map((s) => s.name));
    }
    if (skillProficienciesHidden) {
      const profMap = {};
      skillsState.forEach((s) => {
        profMap[s.name] = s.proficiency;
      });
      skillProficienciesHidden.value = JSON.stringify(profMap);
    }

    if (confirmedCountBadge) {
      if (skillsState.length >= 3) {
        confirmedCountBadge.className = 'badge bg-success-subtle text-success border border-success-subtle';
        confirmedCountBadge.textContent = `${skillsState.length} Skills \u2022 Ready for Step 2`;
      } else {
        confirmedCountBadge.className = 'badge bg-warning-subtle text-warning-emphasis border border-warning-subtle';
        confirmedCountBadge.textContent = `${skillsState.length} / 3 min skills`;
      }
    }

    if (skillsMinAlert && skillsState.length >= 3) {
      skillsMinAlert.classList.add('d-none');
    }

    updateChecklistUI();
    updateCompletenessUI();
    updateStepperUI();
  };

  const renderSkillsList = () => {
    if (!skillsContainer) return;
    skillsContainer.innerHTML = '';

    if (skillsState.length === 0) {
      const emptyBox = document.createElement('div');
      emptyBox.className = 'text-center py-4 px-3 text-muted small bg-light rounded-3 border';
      emptyBox.innerHTML = '<i class="bi bi-stars d-block fs-4 mb-1 text-primary opacity-75"></i>No skills added yet. Add at least 3 skills below or upload your resume.';
      skillsContainer.appendChild(emptyBox);
      syncSkillsHiddenInputs();
      return;
    }

    skillsState.forEach((skillObj, index) => {
      const row = document.createElement('div');
      row.className = 'skill-row-item confirmed-skill-tag';
      row.setAttribute('data-skill', skillObj.name);

      const nameSpan = document.createElement('span');
      nameSpan.className = 'skill-row-name';
      nameSpan.textContent = skillObj.name;
      nameSpan.title = skillObj.name;

      const controls = document.createElement('div');
      controls.className = 'skill-row-controls';

      const select = document.createElement('select');
      select.className = `form-select form-select-sm skill-proficiency-select ${proficiencyClass(skillObj.proficiency)}`;
      select.setAttribute('aria-label', `Proficiency level for ${skillObj.name}`);

      PROFICIENCY_LEVELS.forEach((lvl) => {
        const opt = document.createElement('option');
        opt.value = lvl;
        opt.textContent = lvl;
        if (lvl === skillObj.proficiency) opt.selected = true;
        select.appendChild(opt);
      });

      select.addEventListener('change', () => {
        skillsState[index].proficiency = select.value;
        select.className = `form-select form-select-sm skill-proficiency-select ${proficiencyClass(select.value)}`;
        syncSkillsHiddenInputs();
      });

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'btn btn-sm btn-outline-danger border-0 px-2 remove-confirmed-skill-btn';
      removeBtn.setAttribute('aria-label', `Remove ${skillObj.name}`);
      removeBtn.title = `Remove ${skillObj.name}`;
      removeBtn.innerHTML = '<i class="bi bi-x-lg"></i>';

      removeBtn.addEventListener('click', () => {
        skillsState.splice(index, 1);
        renderSkillsList();
        renderExtractedSkillsReview(pendingExtractedSkills);
      });

      controls.append(select, removeBtn);
      row.append(nameSpan, controls);
      skillsContainer.appendChild(row);
    });

    syncSkillsHiddenInputs();
  };

  const addSkillToState = (rawName, proficiency = 'Intermediate') => {
    const cleanName = String(rawName || '').trim();
    if (!cleanName) return false;
    if (hasSkillCaseInsensitive(cleanName)) return false;

    const validProf = PROFICIENCY_LEVELS.includes(proficiency) ? proficiency : 'Intermediate';
    skillsState.push({ name: cleanName, proficiency: validProf });
    renderSkillsList();
    renderExtractedSkillsReview(pendingExtractedSkills);
    return true;
  };

  if (addNewSkillBtn && newSkillInput) {
    const handleAddManualSkill = () => {
      const prof = newSkillProficiency ? newSkillProficiency.value : 'Intermediate';
      if (addSkillToState(newSkillInput.value, prof)) {
        newSkillInput.value = '';
      } else if (newSkillInput.value.trim()) {
        newSkillInput.value = '';
      }
      newSkillInput.focus();
    };

    addNewSkillBtn.addEventListener('click', handleAddManualSkill);
    newSkillInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        handleAddManualSkill();
      }
    });
  }

  document.querySelectorAll('.quick-add-chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      const prof = newSkillProficiency ? newSkillProficiency.value : 'Intermediate';
      addSkillToState(chip.getAttribute('data-skill'), prof);
    });
  });

  // ==================== Resume Upload & Extracted Skills Review ====================
  const resumeUploadForm = document.getElementById('resumeUploadForm');
  const resumeFileInput = document.getElementById('resume_file');
  const resumeDropzone = document.getElementById('resumeDropzone');
  const selectedResumePreview = document.getElementById('selectedResumePreview');
  const uploadResumeBtn = document.getElementById('uploadResumeBtn');
  const resumeUploadStatus = document.getElementById('resumeUploadStatus');
  const currentResumeBox = document.getElementById('currentResumeBox');

  const extractedSkillsCard = document.getElementById('extractedSkillsCard');
  const extractedSkillsList = document.getElementById('extractedSkillsList');
  const extractedCountBadge = document.getElementById('extractedSkillsCountBadge');
  const selectAllExtractedBtn = document.getElementById('selectAllExtractedBtn');
  const deselectAllExtractedBtn = document.getElementById('deselectAllExtractedBtn');
  const addSelectedExtractedBtn = document.getElementById('addSelectedExtractedBtn');
  const extractedSyncFeedback = document.getElementById('extractedSyncFeedback');

  let droppedResumeFile = null;

  const showStatusBox = (el, type, message) => {
    if (!el) return;
    if (!message) {
      el.className = 'd-none';
      el.textContent = '';
      return;
    }
    el.className = `alert alert-${type} py-2 px-3 small mt-3 mb-0`;
    el.textContent = message;
  };

  const validateResumeFile = (file) => {
    if (!file) return 'Please choose a PDF or DOCX resume file.';
    const ext = file.name.split('.').pop().toLowerCase();
    if (!['pdf', 'docx'].includes(ext)) {
      return 'Invalid file format. Only PDF and DOCX files are supported.';
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      return `File is too large. Maximum allowed size is ${MAX_UPLOAD_MB} MB.`;
    }
    return null;
  };

  const updateSelectedFilePreview = (file) => {
    if (!selectedResumePreview) return;
    if (!file) {
      selectedResumePreview.classList.add('d-none');
      selectedResumePreview.textContent = '';
      return;
    }
    const kb = file.size / 1024;
    const sizeText = kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb.toFixed(1)} KB`;
    selectedResumePreview.textContent = `Selected: ${file.name} (${sizeText})`;
    selectedResumePreview.classList.remove('d-none');
  };

  let pendingDeleteResumeForm = null;
  const deleteResumeModalEl = document.getElementById('deleteResumeModal');
  const confirmDeleteResumeBtn = document.getElementById('confirmDeleteResumeBtn');

  if (confirmDeleteResumeBtn) {
    confirmDeleteResumeBtn.addEventListener('click', async () => {
      if (!pendingDeleteResumeForm) return;
      const deleteForm = pendingDeleteResumeForm;
      const originalHtml = confirmDeleteResumeBtn.innerHTML;
      confirmDeleteResumeBtn.disabled = true;
      confirmDeleteResumeBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span> Removing...';

      try {
        const resp = await fetch(deleteForm.action, {
          method: 'POST',
          headers: {
            'X-Requested-With': 'XMLHttpRequest',
            'X-CSRFToken': getCsrfToken()
          }
        });
        const data = await resp.json();
        if (resp.ok && data.success) {
          if (currentResumeBox) currentResumeBox.classList.add('d-none');
          pendingExtractedSkills = [];
          renderExtractedSkillsReview([]);
          showStatusBox(resumeUploadStatus, 'info', data.message || 'Resume removed.');
        } else {
          showStatusBox(resumeUploadStatus, 'danger', data.error || 'Could not remove resume.');
        }
      } catch (err) {
        showStatusBox(resumeUploadStatus, 'danger', 'Network error while removing resume.');
      } finally {
        confirmDeleteResumeBtn.disabled = false;
        confirmDeleteResumeBtn.innerHTML = originalHtml;
        pendingDeleteResumeForm = null;
        if (deleteResumeModalEl && typeof bootstrap !== 'undefined' && bootstrap.Modal) {
          const modalInstance = bootstrap.Modal.getInstance(deleteResumeModalEl);
          if (modalInstance) modalInstance.hide();
        }
      }
    });
  }

  const bindDeleteResumeHandler = () => {
    const deleteForm = document.getElementById('deleteResumeForm');
    if (!deleteForm) return;
    deleteForm.addEventListener('submit', (e) => {
      e.preventDefault();
      pendingDeleteResumeForm = deleteForm;
      if (deleteResumeModalEl && typeof bootstrap !== 'undefined' && bootstrap.Modal) {
        bootstrap.Modal.getOrCreateInstance(deleteResumeModalEl).show();
      } else {
        deleteForm.submit();
      }
    });
  };

  const renderCurrentResumeBox = (payload) => {
    if (!currentResumeBox) return;
    currentResumeBox.innerHTML = '';

    const wrapper = document.createElement('div');
    wrapper.className = 'mt-3 pt-3 border-top';

    const label = document.createElement('span');
    label.className = 'text-muted small fw-semibold text-uppercase d-block mb-2';
    label.textContent = 'Current Resume';

    const card = document.createElement('div');
    card.className = 'p-2 px-3 bg-light rounded-3 border d-flex align-items-center justify-content-between gap-2';

    const left = document.createElement('div');
    left.className = 'd-flex align-items-center gap-2 text-truncate me-2';
    left.innerHTML = '<i class="bi bi-file-earmark-text-fill fs-4 text-primary flex-shrink-0"></i>';

    const meta = document.createElement('div');
    meta.className = 'text-truncate';
    const fname = document.createElement('div');
    fname.className = 'fw-bold text-dark text-truncate small';
    fname.textContent = payload.filename;
    fname.title = payload.filename;

    const sub = document.createElement('div');
    sub.className = 'text-muted';
    sub.style.fontSize = '0.74rem';
    sub.textContent = `${payload.file_size_formatted || ''} \u2022 Uploaded ${payload.uploaded_at || 'Today'}`;
    meta.append(fname, sub);
    left.appendChild(meta);

    const actions = document.createElement('div');
    actions.className = 'd-flex align-items-center gap-1 flex-shrink-0';

    const dl = document.createElement('a');
    dl.href = payload.download_url;
    dl.className = 'btn btn-outline-primary btn-sm';
    dl.title = 'Download your resume';
    dl.setAttribute('aria-label', 'Download your resume');
    dl.innerHTML = '<i class="bi bi-download"></i>';

    const delForm = document.createElement('form');
    delForm.id = 'deleteResumeForm';
    delForm.action = payload.delete_url;
    delForm.method = 'POST';
    const csrfInput = document.createElement('input');
    csrfInput.type = 'hidden';
    csrfInput.name = 'csrf_token';
    csrfInput.value = getCsrfToken();
    const delBtn = document.createElement('button');
    delBtn.type = 'submit';
    delBtn.className = 'btn btn-outline-danger btn-sm';
    delBtn.title = 'Delete resume';
    delBtn.setAttribute('aria-label', 'Delete resume');
    delBtn.innerHTML = '<i class="bi bi-trash"></i>';
    delForm.append(csrfInput, delBtn);

    actions.append(dl, delForm);
    card.append(left, actions);
    wrapper.append(label, card);
    currentResumeBox.appendChild(wrapper);
    currentResumeBox.classList.remove('d-none');

    bindDeleteResumeHandler();
  };

  function renderExtractedSkillsReview(skills) {
    if (!extractedSkillsCard || !extractedSkillsList) return;

    if (!skills || skills.length === 0) {
      extractedSkillsCard.classList.add('d-none');
      extractedSkillsList.innerHTML = '';
      if (extractedCountBadge) extractedCountBadge.textContent = '0 Found';
      return;
    }

    extractedSkillsCard.classList.remove('d-none');
    if (extractedCountBadge) {
      extractedCountBadge.textContent = `${skills.length} Found`;
    }

    extractedSkillsList.innerHTML = '';
    skills.forEach((skill, idx) => {
      const alreadyAdded = hasSkillCaseInsensitive(skill);
      const label = document.createElement('label');
      label.className = 'extracted-skill-option';
      label.setAttribute('for', `extSkillChk_${idx}`);

      const chk = document.createElement('input');
      chk.type = 'checkbox';
      chk.className = 'form-check-input extracted-skill-checkbox';
      chk.id = `extSkillChk_${idx}`;
      chk.value = skill;
      chk.checked = !alreadyAdded;

      const textWrap = document.createElement('span');
      textWrap.className = 'd-flex align-items-center justify-content-between gap-1 flex-grow-1 min-w-0';

      const nameSpan = document.createElement('span');
      nameSpan.className = 'text-truncate fw-medium text-dark';
      nameSpan.textContent = skill;
      nameSpan.title = skill;

      textWrap.appendChild(nameSpan);
      if (alreadyAdded) {
        const addedTag = document.createElement('span');
        addedTag.className = 'badge bg-success-subtle text-success border border-success-subtle';
        addedTag.style.fontSize = '0.65rem';
        addedTag.textContent = 'Added';
        textWrap.appendChild(addedTag);
      }

      label.append(chk, textWrap);
      extractedSkillsList.appendChild(label);
    });
  }

  if (resumeDropzone && resumeFileInput) {
    resumeDropzone.addEventListener('click', (e) => {
      if (e.target.closest('label[for="resume_file"]')) return;
      resumeFileInput.click();
    });

    ['dragenter', 'dragover'].forEach((evtName) => {
      resumeDropzone.addEventListener(evtName, (e) => {
        e.preventDefault();
        e.stopPropagation();
        resumeDropzone.classList.add('is-dragover');
      });
    });

    ['dragleave', 'drop'].forEach((evtName) => {
      resumeDropzone.addEventListener(evtName, (e) => {
        e.preventDefault();
        e.stopPropagation();
        resumeDropzone.classList.remove('is-dragover');
      });
    });

    resumeDropzone.addEventListener('drop', (e) => {
      const files = e.dataTransfer && e.dataTransfer.files;
      if (files && files.length > 0) {
        droppedResumeFile = files[0];
        try {
          const dt = new DataTransfer();
          dt.items.add(files[0]);
          resumeFileInput.files = dt.files;
        } catch (err) {}
        const errMsg = validateResumeFile(droppedResumeFile);
        if (errMsg) {
          showStatusBox(resumeUploadStatus, 'danger', errMsg);
          updateSelectedFilePreview(null);
        } else {
          showStatusBox(resumeUploadStatus, '', '');
          updateSelectedFilePreview(droppedResumeFile);
        }
      }
    });

    resumeFileInput.addEventListener('change', () => {
      droppedResumeFile = null;
      const file = resumeFileInput.files && resumeFileInput.files[0];
      const errMsg = validateResumeFile(file);
      if (file && errMsg) {
        showStatusBox(resumeUploadStatus, 'danger', errMsg);
        updateSelectedFilePreview(null);
      } else {
        showStatusBox(resumeUploadStatus, '', '');
        updateSelectedFilePreview(file);
      }
    });
  }

  if (resumeUploadForm) {
    resumeUploadForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const file = (resumeFileInput && resumeFileInput.files && resumeFileInput.files[0]) || droppedResumeFile;
      const errMsg = validateResumeFile(file);
      if (errMsg) {
        showStatusBox(resumeUploadStatus, 'warning', errMsg);
        return;
      }

      const formData = new FormData();
      formData.append('resume_file', file);

      if (uploadResumeBtn) {
        uploadResumeBtn.disabled = true;
        uploadResumeBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span> Reading resume...';
      }
      showStatusBox(resumeUploadStatus, 'info', 'Uploading and scanning your resume for skills...');
      showStatusBox(extractedSyncFeedback, '', '');

      try {
        const resp = await fetch(resumeUploadForm.action, {
          method: 'POST',
          headers: {
            'X-Requested-With': 'XMLHttpRequest',
            'X-CSRFToken': getCsrfToken()
          },
          body: formData
        });
        const data = await resp.json();
        if (resp.ok && data.success) {
          showStatusBox(resumeUploadStatus, 'success', data.message);
          renderCurrentResumeBox(data);
          pendingExtractedSkills = Array.isArray(data.skills) ? data.skills : [];
          renderExtractedSkillsReview(pendingExtractedSkills);
          if (pendingExtractedSkills.length === 0) {
            showStatusBox(resumeUploadStatus, 'warning', 'Resume uploaded, but no matching skills were found. You can still add skills manually on the left.');
          }
          if (resumeFileInput) resumeFileInput.value = '';
          droppedResumeFile = null;
          updateSelectedFilePreview(null);
        } else {
          showStatusBox(resumeUploadStatus, 'danger', data.error || 'Could not process resume file.');
        }
      } catch (err) {
        showStatusBox(resumeUploadStatus, 'danger', 'Upload failed due to a network error. Please try again.');
      } finally {
        if (uploadResumeBtn) {
          uploadResumeBtn.disabled = false;
          uploadResumeBtn.innerHTML = '<i class="bi bi-cloud-arrow-up me-1"></i> Upload resume';
        }
      }
    });
  }

  if (selectAllExtractedBtn) {
    selectAllExtractedBtn.addEventListener('click', () => {
      document.querySelectorAll('.extracted-skill-checkbox').forEach((chk) => {
        chk.checked = true;
      });
    });
  }

  if (deselectAllExtractedBtn) {
    deselectAllExtractedBtn.addEventListener('click', () => {
      document.querySelectorAll('.extracted-skill-checkbox').forEach((chk) => {
        chk.checked = false;
      });
    });
  }

  if (addSelectedExtractedBtn) {
    addSelectedExtractedBtn.addEventListener('click', async () => {
      const checkedSkills = Array.from(document.querySelectorAll('.extracted-skill-checkbox:checked'))
        .map((chk) => chk.value.trim())
        .filter(Boolean);

      if (checkedSkills.length === 0) {
        showStatusBox(extractedSyncFeedback, 'warning', 'Please select at least one extracted skill to add.');
        return;
      }

      const syncUrl = addSelectedExtractedBtn.dataset.syncUrl;
      const formData = new FormData();
      formData.append('approved_skills', JSON.stringify(checkedSkills));
      formData.append('current_skills', JSON.stringify(skillsState.map((s) => s.name)));
      const currentProfMap = {};
      skillsState.forEach((s) => {
        currentProfMap[s.name] = s.proficiency;
      });
      formData.append('skill_proficiencies', JSON.stringify(currentProfMap));
      formData.append('mode', 'merge');

      addSelectedExtractedBtn.disabled = true;
      const originalText = addSelectedExtractedBtn.textContent;
      addSelectedExtractedBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span> Adding...';

      try {
        const resp = await fetch(syncUrl, {
          method: 'POST',
          headers: {
            'X-Requested-With': 'XMLHttpRequest',
            'X-CSRFToken': getCsrfToken()
          },
          body: formData
        });
        const data = await resp.json();
        if (resp.ok && data.success) {
          // Merge into skillsState preserving manual skills and existing proficiencies
          checkedSkills.forEach((skillName) => {
            if (!hasSkillCaseInsensitive(skillName)) {
              skillsState.push({ name: skillName, proficiency: 'Intermediate' });
            }
          });
          renderSkillsList();
          renderExtractedSkillsReview(pendingExtractedSkills);
          showStatusBox(extractedSyncFeedback, 'success', data.message || 'Selected skills added to your profile!');
        } else {
          showStatusBox(extractedSyncFeedback, 'danger', data.error || 'Could not add selected skills.');
        }
      } catch (err) {
        showStatusBox(extractedSyncFeedback, 'danger', 'Network error while adding selected skills.');
      } finally {
        addSelectedExtractedBtn.disabled = false;
        addSelectedExtractedBtn.textContent = originalText;
      }
    });
  }

  bindDeleteResumeHandler();

  // ==================== Section 4: Projects, Experience & Certifications ====================
  const projectsJsonHidden = document.getElementById('projectsJsonHidden');
  const experienceJsonHidden = document.getElementById('experienceJsonHidden');
  const certsJsonHidden = document.getElementById('certificationsJsonHidden');

  const setupEntryManager = (cfg) => {
    const listEl = document.getElementById(cfg.listId);
    const editorEl = document.getElementById(cfg.editorId);
    const addToggleBtn = document.getElementById(cfg.addBtnId);
    const saveItemBtn = document.getElementById(cfg.saveBtnId);
    const cancelItemBtn = document.getElementById(cfg.cancelBtnId);
    let editIndex = -1;

    const getInputs = () => cfg.fields.map((f) => ({
      key: f.key,
      required: Boolean(f.required),
      el: document.getElementById(f.inputId)
    }));

    const syncHidden = () => {
      const hiddenEl = document.getElementById(cfg.hiddenId);
      const arr = cfg.getState();
      if (hiddenEl) hiddenEl.value = arr.length > 0 ? JSON.stringify(arr) : '';
      updateChecklistUI();
      updateCompletenessUI();
      updateStepperUI();
    };

    const closeEditor = () => {
      editIndex = -1;
      getInputs().forEach(({ el }) => {
        if (el) {
          el.value = '';
          el.classList.remove('is-invalid');
        }
      });
      if (editorEl) editorEl.classList.add('d-none');
    };

    const openEditor = (index = -1) => {
      editIndex = index;
      const arr = cfg.getState();
      const item = index >= 0 ? arr[index] : null;
      getInputs().forEach(({ key, el }) => {
        if (el) {
          el.value = item && item[key] ? item[key] : '';
          el.classList.remove('is-invalid');
        }
      });
      if (editorEl) {
        editorEl.classList.remove('d-none');
        const firstInput = getInputs()[0]?.el;
        if (firstInput) firstInput.focus();
      }
    };

    const renderList = () => {
      if (!listEl) return;
      listEl.innerHTML = '';
      const arr = cfg.getState();

      if (arr.length === 0) {
        const empty = document.createElement('div');
        empty.className = 'text-muted small fst-italic py-2 px-3 bg-light rounded-3 border';
        empty.textContent = cfg.emptyText;
        listEl.appendChild(empty);
        syncHidden();
        return;
      }

      arr.forEach((item, idx) => {
        const card = document.createElement('div');
        card.className = 'entry-item-card d-flex justify-content-between align-items-start gap-3';

        const body = document.createElement('div');
        body.className = 'min-w-0 flex-grow-1';
        cfg.renderItemBody(body, item);

        const btnGroup = document.createElement('div');
        btnGroup.className = 'd-flex align-items-center gap-1 flex-shrink-0';

        const editBtn = document.createElement('button');
        editBtn.type = 'button';
        editBtn.className = 'btn btn-outline-primary btn-sm';
        editBtn.title = `Edit ${cfg.singular}`;
        editBtn.setAttribute('aria-label', `Edit ${cfg.singular}`);
        editBtn.innerHTML = '<i class="bi bi-pencil"></i>';
        editBtn.addEventListener('click', () => openEditor(idx));

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'btn btn-outline-danger btn-sm';
        delBtn.title = `Remove ${cfg.singular}`;
        delBtn.setAttribute('aria-label', `Remove ${cfg.singular}`);
        delBtn.innerHTML = '<i class="bi bi-trash"></i>';
        delBtn.addEventListener('click', () => {
          arr.splice(idx, 1);
          if (editIndex === idx) closeEditor();
          renderList();
        });

        btnGroup.append(editBtn, delBtn);
        card.append(body, btnGroup);
        listEl.appendChild(card);
      });

      syncHidden();
    };

    const commitEditor = (silent = false) => {
      if (!editorEl || editorEl.classList.contains('d-none')) return true;
      const inputs = getInputs();
      const entry = {};
      let missingRequired = false;

      inputs.forEach(({ key, required, el }) => {
        const val = el ? el.value.trim() : '';
        entry[key] = val;
        if (required && !val) {
          missingRequired = true;
          if (!silent && el) el.classList.add('is-invalid');
        } else if (el) {
          el.classList.remove('is-invalid');
        }
      });

      if (missingRequired) {
        return false;
      }

      const arr = cfg.getState();
      if (editIndex >= 0) {
        arr[editIndex] = entry;
      } else {
        arr.push(entry);
      }
      closeEditor();
      renderList();
      return true;
    };

    if (addToggleBtn) addToggleBtn.addEventListener('click', () => openEditor(-1));
    if (cancelItemBtn) cancelItemBtn.addEventListener('click', closeEditor);
    if (saveItemBtn) saveItemBtn.addEventListener('click', () => commitEditor(false));

    renderList();

    return {
      flushDraftIfOpen: () => commitEditor(true),
      syncHidden
    };
  };

  const projectManager = setupEntryManager({
    singular: 'project',
    listId: 'projectsList',
    editorId: 'projectEditor',
    addBtnId: 'addProjectBtn',
    saveBtnId: 'saveProjectItemBtn',
    cancelBtnId: 'cancelProjectItemBtn',
    hiddenId: 'projectsJsonHidden',
    emptyText: 'No projects added yet. Click "+ Add Project" to showcase your work.',
    getState: () => projectsState,
    fields: [
      { key: 'title', inputId: 'projectTitleInput', required: true },
      { key: 'tech', inputId: 'projectTechInput' },
      { key: 'description', inputId: 'projectDescInput' }
    ],
    renderItemBody: (container, item) => {
      const title = document.createElement('div');
      title.className = 'fw-bold text-dark small';
      title.textContent = item.title;
      container.appendChild(title);

      if (item.tech) {
        const tech = document.createElement('div');
        tech.className = 'text-primary small fw-medium mt-1';
        tech.textContent = item.tech;
        container.appendChild(tech);
      }
      if (item.description) {
        const desc = document.createElement('div');
        desc.className = 'text-muted small mt-1';
        desc.textContent = item.description;
        container.appendChild(desc);
      }
    }
  });

  const experienceManager = setupEntryManager({
    singular: 'experience',
    listId: 'experienceList',
    editorId: 'experienceEditor',
    addBtnId: 'addExperienceBtn',
    saveBtnId: 'saveExperienceItemBtn',
    cancelBtnId: 'cancelExperienceItemBtn',
    hiddenId: 'experienceJsonHidden',
    emptyText: 'No experience added yet. Add internships, freelance work, or training.',
    getState: () => experienceState,
    fields: [
      { key: 'role', inputId: 'expRoleInput', required: true },
      { key: 'organization', inputId: 'expOrgInput' },
      { key: 'duration', inputId: 'expDurationInput' },
      { key: 'description', inputId: 'expDescInput' }
    ],
    renderItemBody: (container, item) => {
      const role = document.createElement('div');
      role.className = 'fw-bold text-dark small';
      role.textContent = item.role;
      container.appendChild(role);

      const metaParts = [item.organization, item.duration].filter(Boolean);
      if (metaParts.length > 0) {
        const meta = document.createElement('div');
        meta.className = 'text-primary small fw-medium mt-1';
        meta.textContent = metaParts.join(' \u2022 ');
        container.appendChild(meta);
      }
      if (item.description) {
        const desc = document.createElement('div');
        desc.className = 'text-muted small mt-1';
        desc.textContent = item.description;
        container.appendChild(desc);
      }
    }
  });

  const certManager = setupEntryManager({
    singular: 'certificate',
    listId: 'certificationsList',
    editorId: 'certEditor',
    addBtnId: 'addCertBtn',
    saveBtnId: 'saveCertItemBtn',
    cancelBtnId: 'cancelCertItemBtn',
    hiddenId: 'certificationsJsonHidden',
    emptyText: 'No certificates added yet. Click "+ Add Certificate" to list courses or certifications.',
    getState: () => certsState,
    fields: [
      { key: 'name', inputId: 'certNameInput', required: true },
      { key: 'issuer', inputId: 'certIssuerInput' },
      { key: 'year', inputId: 'certYearInput' }
    ],
    renderItemBody: (container, item) => {
      const name = document.createElement('div');
      name.className = 'fw-bold text-dark small';
      name.textContent = item.name;
      container.appendChild(name);

      const metaParts = [item.issuer, item.year].filter(Boolean);
      if (metaParts.length > 0) {
        const meta = document.createElement('div');
        meta.className = 'text-muted small mt-1';
        meta.textContent = metaParts.join(' \u2022 ');
        container.appendChild(meta);
      }
    }
  });

  // ==================== Form Submission & Validation ====================
  const syncAllBeforeSubmit = () => {
    projectManager.flushDraftIfOpen();
    experienceManager.flushDraftIfOpen();
    certManager.flushDraftIfOpen();
    projectManager.syncHidden();
    experienceManager.syncHidden();
    certManager.syncHidden();
    syncSkillsHiddenInputs();
    if (activeSectionHidden) activeSectionHidden.value = activeSection;
  };

  if (profileForm) {
    profileForm.addEventListener('submit', () => {
      syncAllBeforeSubmit();
    });
  }

  if (saveAndContinueBtn) {
    saveAndContinueBtn.addEventListener('click', (e) => {
      syncAllBeforeSubmit();
      if (skillsState.length < 3) {
        e.preventDefault();
        showSection('skills', true);
        if (skillsMinAlert && skillsMinAlertText) {
          skillsMinAlertText.textContent = `Please add at least 3 skills (currently ${skillsState.length} of 3) before saving & continuing to Step 2.`;
          skillsMinAlert.classList.remove('d-none');
        }
        if (newSkillInput) newSkillInput.focus();
      }
    });
  }

  // Initial Render
  renderSkillsList();
  renderExtractedSkillsReview(pendingExtractedSkills);
  updateChecklistUI();
  updateCompletenessUI();
  showSection(activeSection, false);
});
