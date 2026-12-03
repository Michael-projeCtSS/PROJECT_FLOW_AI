/* ProjectFlow — small controls of single views. No HTML injection, remote resources or writes to project data. */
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

  /* a searchable list (devices): every word must be in the text of the item */
  document.querySelectorAll('[data-list]').forEach(function (root) {
    var input = root.querySelector('[data-list-filter]'), items = Array.from(root.querySelectorAll('[data-list-item]'));
    var count = root.querySelector('[data-list-count]'), empty = root.querySelector('[data-list-empty]');
    var texts = items.map(function (i) { return i.textContent.toLocaleLowerCase('pl'); });
    input.addEventListener('input', function () {
      var words = input.value.trim().toLocaleLowerCase('pl').split(/\s+/).filter(Boolean), shown = 0;
      items.forEach(function (item, k) {
        var ok = words.every(function (w) { return texts[k].includes(w); });
        item.hidden = !ok; if (ok) shown++;
      });
      count.textContent = String(shown); empty.hidden = shown > 0;
    });
    function target() {
      var id = decodeURIComponent(window.location.hash.slice(1)), item = id && document.getElementById(id);
      if (item && item.matches('details[data-list-item]')) { item.open = true; item.scrollIntoView({ block: 'center' }); }
    }
    window.addEventListener('hashchange', target); target();
  });
  /* recently used projects on the dashboard: order only, kept in this browser, never more than the server listed */
  var KEY = 'pf.recent', recent = [];
  try { recent = JSON.parse(localStorage.getItem(KEY) || '[]'); if (!Array.isArray(recent)) recent = []; } catch (e) { recent = []; }
  var tabs = document.querySelector('.ptabs[data-project]');
  if (tabs) {
    recent = [tabs.dataset.project].concat(recent.filter(function (p) { return p !== tabs.dataset.project; })).slice(0, 12);
    try { localStorage.setItem(KEY, JSON.stringify(recent)); } catch (e) { /* ignore */ }
  }
  document.querySelectorAll('[data-recent-projects]').forEach(function (strip) {
    var limit = parseInt(strip.dataset.recentProjects, 10), chips = Array.from(strip.querySelectorAll('.proj-chip'));
    if (!limit || !chips.length) return;
    var rank = function (c) { var i = recent.indexOf(c.dataset.project); return i < 0 ? 1000 + chips.indexOf(c) : i; };
    var order = chips.slice().sort(function (a, b) { return rank(a) - rank(b); }), last = strip.querySelector('a.btn');
    order.forEach(function (c, i) { strip.insertBefore(c, last); c.hidden = i >= limit; });
    var label = strip.querySelector('[data-recent-label]');
    if (label && recent.length) label.textContent = 'Ostatnio używane';
  });
  document.addEventListener('click', function (e) {
    document.querySelectorAll('details.proj-chip[open]').forEach(function (d) { if (!d.contains(e.target)) d.open = false; });
  });
})();
