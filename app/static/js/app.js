// KATILIM Client-side Helper Script (CSP-safe external script)
document.addEventListener('DOMContentLoaded', () => {
  // Initialize Bootstrap tooltips if any
  const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
  tooltipTriggerList.map((el) => new bootstrap.Tooltip(el));

  // Quick-mark batch attendance helpers
  const btnMarkAllPresent = document.getElementById('btn-mark-all-present');
  const btnMarkAllAbsent = document.getElementById('btn-mark-all-absent');

  if (btnMarkAllPresent) {
    btnMarkAllPresent.addEventListener('click', () => {
      document.querySelectorAll('input[type="radio"][value="present"]').forEach((radio) => {
        radio.checked = true;
      });
    });
  }

  if (btnMarkAllAbsent) {
    btnMarkAllAbsent.addEventListener('click', () => {
      document.querySelectorAll('input[type="radio"][value="absent"]').forEach((radio) => {
        radio.checked = true;
      });
    });
  }

  // Print Report buttons (CSP-safe replacement for inline onclick="window.print()")
  document.querySelectorAll('[data-print-report]').forEach((btn) => {
    btn.addEventListener('click', () => window.print());
  });

  // Confirmation dialogs for destructive actions
  document.querySelectorAll('[data-confirm]').forEach((el) => {
    el.addEventListener('click', (e) => {
      const message = el.getAttribute('data-confirm') || 'Are you sure you want to proceed?';
      if (!confirm(message)) {
        e.preventDefault();
      }
    });
  });

  // Student dashboard: focus PIN input when attendance-code panel opens
  document.querySelectorAll('.collapse[id^="pinFormPanel-"]').forEach((panel) => {
    panel.addEventListener('shown.bs.collapse', () => {
      const input = panel.querySelector('input[name="pin_code"]');
      if (input) input.focus();
    });
  });

  // Student dashboard: submit server-side status filter across all pages
  const statusFilter = document.getElementById('historyStatusFilter');
  const historyFilterForm = document.getElementById('studentHistoryFilterForm');
  if (statusFilter && historyFilterForm) {
    statusFilter.addEventListener('change', () => {
      historyFilterForm.submit();
    });
  }

  // Admin User Manager: dynamically scope Group options to selected Course & Academic Year
  const adminUsersForm = document.getElementById('adminUsersFilterForm');
  if (adminUsersForm) {
    const courseSel = document.getElementById('userCourseFilter');
    const yearSel = document.getElementById('userYearFilter');
    const groupSel = document.getElementById('userGroupFilter');
    let groupsMap = {};
    let allGroups = [];
    try {
      groupsMap = JSON.parse(adminUsersForm.getAttribute('data-groups-map') || '{}');
      allGroups = JSON.parse(adminUsersForm.getAttribute('data-all-groups') || '[]');
    } catch (e) {
      groupsMap = {};
      allGroups = [];
    }

    const updateGroupOptions = () => {
      if (!courseSel || !yearSel || !groupSel) return;
      const c = courseSel.value;
      const y = yearSel.value;
      const prev = groupSel.value;
      let opts = allGroups;

      if (c && y) {
        opts = groupsMap[`${c}||${y}`] || allGroups;
      } else if (c) {
        const s = new Set();
        Object.keys(groupsMap).forEach((k) => {
          if (k.startsWith(`${c}||`)) groupsMap[k].forEach((g) => s.add(g));
        });
        opts = s.size ? Array.from(s).sort() : allGroups;
      } else if (y) {
        const s = new Set();
        Object.keys(groupsMap).forEach((k) => {
          if (k.endsWith(`||${y}`)) groupsMap[k].forEach((g) => s.add(g));
        });
        opts = s.size ? Array.from(s).sort() : allGroups;
      }

      groupSel.innerHTML = '<option value="">All Groups</option>';
      opts.forEach((g) => {
        const opt = document.createElement('option');
        opt.value = g;
        opt.textContent = g;
        if (g === prev) opt.selected = true;
        groupSel.appendChild(opt);
      });
    };

    if (courseSel) courseSel.addEventListener('change', updateGroupOptions);
    if (yearSel) yearSel.addEventListener('change', updateGroupOptions);
  }

  // Teacher dashboard: client-side status filter for Recent Attendance Sessions
  const teacherSessionFilter = document.getElementById('teacherSessionFilter');
  const teacherSessionsTable = document.getElementById('teacherRecentSessionsTable');
  if (teacherSessionFilter && teacherSessionsTable) {
    teacherSessionFilter.addEventListener('change', () => {
      const selected = teacherSessionFilter.value;
      teacherSessionsTable.querySelectorAll('tbody tr[data-session-state]').forEach((row) => {
        const match = selected === 'all' || row.getAttribute('data-session-state') === selected;
        row.style.display = match ? '' : 'none';
      });
    });
  }

  // Teacher create session: pre-fill assigned subject when selecting course/year/group
  const assignmentSelect = document.getElementById('assignmentSelect');
  const sessionSubject = document.getElementById('sessionSubject');
  if (assignmentSelect && sessionSubject) {
    assignmentSelect.addEventListener('change', () => {
      const opt = assignmentSelect.options[assignmentSelect.selectedIndex];
      const assignedSubject = opt ? opt.getAttribute('data-subject') : '';
      if (assignedSubject && !sessionSubject.value.trim()) {
        sessionSubject.value = assignedSubject;
      }
    });
  }

  // Admin User Management: populate Permanent Deletion Warning Modal (CSP-safe)
  const permDeleteModal = document.getElementById('permanentDeleteUserModal');
  if (permDeleteModal) {
    permDeleteModal.addEventListener('show.bs.modal', (event) => {
      const trigger = event.relatedTarget;
      if (!trigger) return;

      const deleteUrl = trigger.getAttribute('data-delete-url') || '';
      const fullName = trigger.getAttribute('data-user-name') || 'this user';
      const username = trigger.getAttribute('data-user-username') || '';
      const role = trigger.getAttribute('data-user-role') || 'student';

      const form = document.getElementById('permanentDeleteUserForm');
      const nameEl = document.getElementById('permDeleteUserName');
      const userEl = document.getElementById('permDeleteUsername');
      const impactList = document.getElementById('permDeleteImpactList');

      if (form) form.setAttribute('action', deleteUrl);
      if (nameEl) nameEl.textContent = fullName;
      if (userEl) userEl.textContent = username ? `@${username}` : '';

      if (impactList) {
        let bullets = [];
        if (role === 'student') {
          bullets = [
            'The student account, login credentials, and active course enrollments will be permanently deleted (they will not appear in future sessions).',
            'Any open correction disputes for this student will be removed.',
            'Past attendance records they already signed will remain visible on historical attendance sheets (marked as Account Deleted).'
          ];
        } else if (role === 'teacher') {
          bullets = [
            'The teacher account, login credentials, and all teacher group assignments will be permanently deleted.',
            'Any courses assigned to this teacher will be marked as Unassigned.',
            'Past attendance sessions and student attendance records will be preserved (detached from this teacher).'
          ];
        } else {
          bullets = [
            'The administrator account and login credentials will be permanently deleted.',
            'Historical system audit logs will be preserved.'
          ];
        }
        impactList.innerHTML = '';
        bullets.forEach((text) => {
          const li = document.createElement('li');
          li.textContent = text;
          impactList.appendChild(li);
        });
      }
    });
  }

  // Apple-Inspired Homepage Gallery (CSP-safe, auto-advance + manual + swipe + pause/play)
  const galleryShell = document.getElementById('katilimAppleGallery');
  if (galleryShell) {
    const track = galleryShell.querySelector('.apple-gallery-track');
    const slides = Array.from(galleryShell.querySelectorAll('.apple-gallery-slide'));
    const dots = Array.from(galleryShell.querySelectorAll('.apple-gallery-dot'));
    const viewport = galleryShell.querySelector('.apple-gallery-viewport');
    const prevBtn = galleryShell.querySelector('.apple-gallery-arrow--prev');
    const nextBtn = galleryShell.querySelector('.apple-gallery-arrow--next');
    const toggleBtn = galleryShell.querySelector('.apple-gallery-toggle');
    const intervalMs = parseInt(galleryShell.getAttribute('data-interval') || '4000', 10);

    let currentIndex = 0;
    let isPaused = false;
    let isHovered = false;
    let timerId = null;
    let touchStartX = null;

    const restartPillAnimation = () => {
      dots.forEach((dot, idx) => {
        dot.classList.toggle('is-active', idx === currentIndex);
        dot.setAttribute('aria-current', idx === currentIndex ? 'true' : 'false');
        const fill = dot.querySelector('.apple-gallery-dot-fill');
        if (fill) {
          fill.style.animation = 'none';
          // Force reflow so the 4s progress pill restarts cleanly
          void fill.offsetWidth;
          fill.style.animation = '';
        }
      });
    };

    const goToSlide = (index) => {
      if (!slides.length) return;
      currentIndex = (index + slides.length) % slides.length;
      if (track) {
        track.style.transform = `translate3d(-${currentIndex * 100}%, 0, 0)`;
      }
      slides.forEach((slide, idx) => {
        slide.classList.toggle('is-active', idx === currentIndex);
        slide.setAttribute('aria-hidden', idx === currentIndex ? 'false' : 'true');
      });
      restartPillAnimation();
    };

    const stopTimer = () => {
      if (timerId) {
        clearInterval(timerId);
        timerId = null;
      }
    };

    const startTimer = () => {
      stopTimer();
      if (isPaused || isHovered || slides.length <= 1) return;
      timerId = setInterval(() => {
        goToSlide(currentIndex + 1);
      }, intervalMs);
    };

    const updatePauseState = () => {
      galleryShell.classList.toggle('is-paused', isPaused || isHovered);
      if (toggleBtn) {
        toggleBtn.setAttribute('aria-label', isPaused ? 'Play slideshow' : 'Pause slideshow');
        toggleBtn.innerHTML = isPaused
          ? '<i class="bi bi-play-fill"></i>'
          : '<i class="bi bi-pause-fill"></i>';
      }
    };

    if (viewport) {
      viewport.addEventListener('click', (e) => {
        const rect = viewport.getBoundingClientRect();
        const clickX = e.clientX - rect.left;
        if (clickX < rect.width * 0.25) {
          goToSlide(currentIndex - 1);
        } else {
          goToSlide(currentIndex + 1);
        }
        startTimer();
      });
    }

    if (prevBtn) {
      prevBtn.addEventListener('click', () => {
        goToSlide(currentIndex - 1);
        startTimer();
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener('click', () => {
        goToSlide(currentIndex + 1);
        startTimer();
      });
    }
    dots.forEach((dot, idx) => {
      dot.addEventListener('click', () => {
        goToSlide(idx);
        startTimer();
      });
    });
    if (toggleBtn) {
      toggleBtn.addEventListener('click', () => {
        isPaused = !isPaused;
        updatePauseState();
        if (isPaused) {
          stopTimer();
        } else {
          goToSlide(currentIndex);
          startTimer();
        }
      });
    }

    galleryShell.addEventListener('mouseenter', () => {
      isHovered = true;
      updatePauseState();
      stopTimer();
    });
    galleryShell.addEventListener('mouseleave', () => {
      isHovered = false;
      updatePauseState();
      startTimer();
    });

    galleryShell.addEventListener('touchstart', (e) => {
      if (e.touches && e.touches.length === 1) {
        touchStartX = e.touches[0].clientX;
      }
    }, { passive: true });

    galleryShell.addEventListener('touchend', (e) => {
      if (touchStartX === null || !e.changedTouches || !e.changedTouches.length) return;
      const deltaX = e.changedTouches[0].clientX - touchStartX;
      touchStartX = null;
      if (Math.abs(deltaX) > 40) {
        goToSlide(deltaX < 0 ? currentIndex + 1 : currentIndex - 1);
        startTimer();
      }
    }, { passive: true });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowLeft') {
        goToSlide(currentIndex - 1);
        startTimer();
      } else if (e.key === 'ArrowRight') {
        goToSlide(currentIndex + 1);
        startTimer();
      }
    });

    goToSlide(0);
    updatePauseState();
    startTimer();
  }

  // Course Report Chart (CSP-safe Chart.js initialization)
  const statusCanvas = document.getElementById('statusChart');
  if (statusCanvas && typeof Chart !== 'undefined') {
    const breakdown = JSON.parse(statusCanvas.getAttribute('data-breakdown') || '[0,0,0,0]');
    new Chart(statusCanvas.getContext('2d'), {
      type: 'doughnut',
      data: {
        labels: ['Present', 'Late', 'Absent', 'Excused'],
        datasets: [{
          data: breakdown,
          backgroundColor: ['#15803D', '#A16207', '#B91C1C', '#2563EB'],
          borderColor: '#FFFFFF',
          borderWidth: 2,
          hoverOffset: 6
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '66%',
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: (ctx) => ` ${ctx.label}: ${ctx.raw}`
            }
          }
        }
      }
    });
  }
});
