// AttendEase Client-side Helper Script
document.addEventListener('DOMContentLoaded', () => {
  // Initialize Bootstrap tooltips if any
  const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
  tooltipTriggerList.map((el) => new bootstrap.Tooltip(el));

  // Quick-mark batch attendance helpers
  const btnMarkAllPresent = document.getElementById('btn-mark-all-present');
  const btnMarkAllAbsent = document.getElementById('btn-mark-all-absent');

  if (btnMarkAllPresent) {
    btnMarkAllPresent.addEventListener('click', () => {
      document.querySelectorAll('input[type="radio"][value="present"]').forEach(radio => {
        radio.checked = true;
      });
    });
  }

  if (btnMarkAllAbsent) {
    btnMarkAllAbsent.addEventListener('click', () => {
      document.querySelectorAll('input[type="radio"][value="absent"]').forEach(radio => {
        radio.checked = true;
      });
    });
  }

  // Confirmation dialogs for destructive actions
  document.querySelectorAll('[data-confirm]').forEach(el => {
    el.addEventListener('click', (e) => {
      const message = el.getAttribute('data-confirm') || 'Are you sure you want to proceed?';
      if (!confirm(message)) {
        e.preventDefault();
      }
    });
  });
});
