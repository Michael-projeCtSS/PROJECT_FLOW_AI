/* Workspace 03 controls. No HTML injection, remote resources or writes to project data. */
(function () {
  'use strict';
  document.querySelectorAll('[data-pf-workspace]').forEach(function (root) {
    var buttons = Array.from(root.querySelectorAll('[data-pf-view]'));
    var panels = Array.from(root.querySelectorAll('[data-pf-panel]'));
    buttons.forEach(function (button) {
      button.addEventListener('click', function () {
        buttons.forEach(function (b) { b.setAttribute('aria-pressed', String(b === button)); });
        panels.forEach(function (p) { p.hidden = p.dataset.pfPanel !== button.dataset.pfView; });
      });
    });
    root.querySelectorAll('[data-pf-task]').forEach(function (button) {
      button.addEventListener('click', function () {
        if (buttons[0]) buttons[0].click();
        var row = document.getElementById('task-' + button.dataset.pfTask);
        if (row) {
          // Existing table drawer uses the existing, ACL-filtered row data.
          var panel = row.closest('[data-table]');
          if (panel) panel.querySelectorAll('[data-filter]').forEach(function (f) { f.value = ''; f.dispatchEvent(new Event('input', {bubbles:true})); });
          row.scrollIntoView({block:'center'}); row.click();
        }
      });
    });
  });
  document.querySelectorAll('[data-pf-docs]').forEach(function (root) {
    var text = root.querySelector('[data-pf-doc-text]'), status = root.querySelector('[data-pf-doc-status]');
    var cards = Array.from(root.querySelectorAll('[data-pf-doc]'));
    function filter() {
      var query = text.value.trim().toLocaleLowerCase('pl'), count = 0;
      cards.forEach(function (card) {
        var match = (!status.value || card.dataset.pfDoc === status.value) && (!query || card.textContent.toLocaleLowerCase('pl').includes(query));
        card.hidden = !match; if (match) count++;
      });
      root.querySelector('[data-pf-doc-count]').textContent = String(count);
      root.querySelector('[data-pf-doc-empty]').hidden = count > 0;
    }
    text.addEventListener('input', filter); status.addEventListener('change', filter);
  });
})();
