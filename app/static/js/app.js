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

  // Student dashboard: client-side status filter for Attendance History
  const statusFilter = document.getElementById('historyStatusFilter');
  const historyTable = document.getElementById('attendanceHistoryTable');
  if (statusFilter && historyTable) {
    statusFilter.addEventListener('change', () => {
      const selected = statusFilter.value;
      historyTable.querySelectorAll('tbody tr[data-status]').forEach((row) => {
        const match = selected === 'all' || row.getAttribute('data-status') === selected;
        row.style.display = match ? '' : 'none';
      });
    });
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
});
