/* ProjectFlow — first-steps hint, the schedule (Gantt) and the relation map. Local, no libraries,
   CSP-safe (no inline styles in markup; positions through CSSOM / SVG attributes; data read from JSON blocks as text). */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var NS = 'http://www.w3.org/2000/svg';
  var store = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* ignore */ } }
  };
  function svg(tag, attrs, parent) {
    var e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(e);
    return e;
  }
  function html(tag, cls, text, parent) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  function detailList(dl, fields) {
    clear(dl);
    Object.keys(fields).forEach(function (k) {
      var v = fields[k];
      if (v === '' || v === null || v === undefined) return;
      html('dt', '', k, dl); html('dd', '', String(v), dl);
    });
  }
  function links(box, items) {
    clear(box);
    items.forEach(function (l) { if (!l[1]) return; var a = html('a', 'btn btn-sm', l[0], box); a.href = l[1]; });
  }

  /* --- first steps: shown until skipped; "Pokaż ponownie wprowadzenie" on the help page restores it --- */
  var intro = $('[data-intro]');
  if (intro && store.get('pf.intro.done') !== '1') intro.hidden = false;
  $$('[data-intro-skip]').forEach(function (b) { b.addEventListener('click', function () { store.set('pf.intro.done', '1'); if (intro) intro.hidden = true; }); });
  $$('[data-intro-restart]').forEach(function (b) { b.addEventListener('click', function () { store.set('pf.intro.done', null); window.location.href = '/home#intro'; }); });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') $$('details.help-tip[open], details.ptabs-more[open]').forEach(function (d) { d.open = false; });
  });
  document.addEventListener('click', function (e) {
    $$('details.help-tip[open], details.ptabs-more[open]').forEach(function (d) { if (!d.contains(e.target)) d.open = false; });
  });

  /* --- dates as day numbers (UTC, calendar days) --- */
  function dnum(iso) { return Math.round(Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) / 864e5); }
  function diso(n) { return new Date(n * 864e5).toISOString().slice(0, 10); }
  var MONTHS = ['sty', 'lut', 'mar', 'kwi', 'maj', 'cze', 'lip', 'sie', 'wrz', 'paź', 'lis', 'gru'];
  function daysToMonth(d) { return Math.round((Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1) - d.getTime()) / 864e5); }
  var TONE_LABEL = { planned: 'Zaplanowane', done: 'Zakończone', late: 'Po terminie', risk: 'Zagrożone', waiting: 'Oczekujące' };

  /* ================================= Gantt ================================= */
  function initGantt(card) {
    var dataEl = $('#schedule-data');
    if (!dataEl) return;
    var data = JSON.parse(dataEl.textContent);
    var pid = encodeURIComponent(card.dataset.project);
    var root = $('[data-gantt-root]', card);
    var ROW = 26;
    var SCALES = { day: 26, week: 7, month: 2 };
    var LATE_GROUPS = ['Zadania dodatkowe', 'Testy FAT/SAT', 'Przekazania', 'Dostawy materiałów'];
    var critical = {};
    (data.critical.tasks || []).forEach(function (t) { critical[t] = true; });
    var items = data.rows.map(function (r) { return Object.assign({ type: r.x ? 'extra' : 'task' }, r); }).concat(data.milestones.map(function (m) {
      return { type: 'mark', id: m.id, t: m.title, g: m.group, c: m.tone, k: 'mark', a: '', b: m.date, d: m.date, o: '', s: m.state, src: m.src, kind: m.kind };
    }));
    var order = [];
    items.forEach(function (it) { if (order.indexOf(it.g) < 0 && LATE_GROUPS.indexOf(it.g) < 0) order.push(it.g); });
    LATE_GROUPS.forEach(function (g) { if (items.some(function (it) { return it.g === g; })) order.push(g); });
    var start = dnum(data.range.min) - 7, end = dnum(data.range.max) + 21, today = dnum(data.today);
    var st = { scale: 'fit', px: 7, collapsed: {}, owner: '', tone: '', text: '', links: true, crit: false, sel: null, list: [] };

    clear(root);
    var grid = html('div', 'g-grid', null, root);
    html('div', 'g-corner', 'Zadanie', grid);
    var axisWrap = html('div', 'g-axis', null, grid);
    var axis = svg('svg', { class: 'g-svg', height: 40, 'aria-hidden': 'true' }, axisWrap);
    var names = html('div', 'g-names', null, grid);
    var spacer = html('div', 'g-spacer', null, names);
    names.setAttribute('role', 'list');
    names.setAttribute('aria-label', 'Pozycje harmonogramu');
    var body = html('div', 'g-body', null, grid);
    var chart = svg('svg', { class: 'g-svg', role: 'img', 'aria-label': 'Wykres Gantta' }, body);
    var defs = svg('defs', {}, chart);
    var marker = svg('marker', { id: 'g-arrow', viewBox: '0 0 8 8', refX: 7, refY: 4, markerWidth: 7, markerHeight: 7, orient: 'auto' }, defs);
    svg('path', { d: 'M0,0 L8,4 L0,8 z', class: 'g-arrow' }, marker);
    var bgLayer = svg('g', {}, chart), staticLayer = svg('g', {}, chart), rowLayer = svg('g', {}, chart), linkLayer = svg('g', {}, chart);
    var L = data.labels || {};
    function lbl(v) { return L[v] || v || ''; }

    function X(iso) { return (dnum(iso) - start) * st.px; }
    function visible(it) {
      if (st.owner && it.o !== st.owner) return false;
      if (st.tone && it.c !== st.tone) return false;
      if (st.text) { var q = st.text; if ((it.id + ' ' + it.t).toLowerCase().indexOf(q) < 0) return false; }
      return true;
    }
    function buildList() {
      var list = [];
      order.forEach(function (g) {
        var rows = items.filter(function (it) { return it.g === g && visible(it); });
        if (!rows.length) return;
        var dates = [];  // the span of a group: the first and the last date of its visible rows — nothing is estimated
        rows.forEach(function (r) { if (r.a) dates.push(r.a); if (r.b) dates.push(r.b); });
        dates.sort();
        list.push({ type: 'group', g: g, count: rows.length, late: rows.filter(function (r) { return r.c === 'late'; }).length,
          a: dates[0] || '', b: dates[dates.length - 1] || '' });
        if (!st.collapsed[g]) rows.forEach(function (r) { list.push(r); });
      });
      st.list = list;
      st.index = {};
      list.forEach(function (r, i) { if (r.type !== 'group') st.index[r.id + '|' + r.type] = i; });
      var hidden = data.links.filter(function (l) { return st.index[l[0] + '|task'] === undefined || st.index[l[1] + '|task'] === undefined; }).length;
      var note = $('[data-hidden-links]', card);
      if (note) {
        note.hidden = !hidden || !st.links;
        note.textContent = hidden + (hidden === 1 ? ' zależność prowadzi' : ' zależności prowadzi') + ' do ukrytych wierszy (filtr lub zwinięta grupa) — nie jest rysowana';
      }
    }
    function setScale(name) {
      st.scale = name;
      if (name === 'fit') {
        var w = Math.max(body.clientWidth - 24, 300);
        st.px = Math.max(1.2, Math.min(30, w / (end - start)));
      } else st.px = SCALES[name];
      $$('[data-scale]', card).forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.scale === name)); });
      render();
    }
    function drawAxis(width) {
      clear(axis);
      axis.setAttribute('width', width);
      var px = st.px, mode = px >= 18 ? 'day' : px >= 4 ? 'week' : 'month';
      for (var n = start; n <= end; n++) {
        var iso = diso(n), d = new Date(n * 864e5), x = (n - start) * px, first = d.getUTCDate() === 1;
        if (mode === 'day') {
          svg('line', { x1: x, x2: x, y1: first ? 0 : 22, y2: 40, class: 'g-tick' + (first ? ' major' : '') }, axis);
          svg('text', { x: x + px / 2, y: 34, 'text-anchor': 'middle' }, axis).textContent = d.getUTCDate();
          if (first || (n === start && daysToMonth(d) * px > 64)) svg('text', { x: x + 3, y: 14, class: 'major' }, axis).textContent = MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
        } else if (mode === 'week') {
          if (d.getUTCDay() === 1) {
            svg('line', { x1: x, x2: x, y1: 22, y2: 40, class: 'g-tick' }, axis);
            svg('text', { x: x + 3, y: 34 }, axis).textContent = iso.slice(8, 10) + '.' + iso.slice(5, 7);
          }
          if (first) svg('line', { x1: x, x2: x, y1: 0, y2: 40, class: 'g-tick major' }, axis);
          if (first || (n === start && daysToMonth(d) * px > 64)) svg('text', { x: x + 3, y: 14, class: 'major' }, axis).textContent = MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
        } else if (first) {
          svg('line', { x1: x, x2: x, y1: 0, y2: 40, class: 'g-tick' + (d.getUTCMonth() === 0 ? ' major' : '') }, axis);
          svg('text', { x: x + 3, y: 26, class: d.getUTCMonth() === 0 ? 'major' : '' }, axis).textContent = MONTHS[d.getUTCMonth()] + (d.getUTCMonth() === 0 || px >= 3 ? ' ' + String(d.getUTCFullYear()).slice(2) : '');
        }
      }
      var tx = (today - start) * px + px / 2;
      svg('line', { x1: tx, x2: tx, y1: 0, y2: 40, class: 'g-today' }, axis);
    }
    function render() {
      buildList();
      var height = Math.max(st.list.length * ROW, body.clientHeight - 4), width = (end - start) * st.px;
      spacer.style.height = (st.list.length * ROW) + 'px';
      chart.setAttribute('width', width);
      chart.setAttribute('height', height);
      drawAxis(width);
      clear(staticLayer);
      var px = st.px, mode = px >= 18 ? 'day' : px >= 4 ? 'week' : 'month';
      for (var n = start; n <= end; n++) {
        var d = new Date(n * 864e5);
        if ((mode === 'day') || (mode === 'week' && d.getUTCDay() === 1) || (mode === 'month' && d.getUTCDate() === 1)) {
          svg('line', { x1: (n - start) * px, x2: (n - start) * px, y1: 0, y2: height, class: 'g-tick' + (d.getUTCDate() === 1 ? ' major' : '') }, staticLayer);
        }
      }
      ['planned_start', 'planned_end'].forEach(function (k) {
        if (data.project[k]) { var x = X(data.project[k]); var l = svg('line', { x1: x, x2: x, y1: 0, y2: height, class: 'g-project' }, staticLayer); svg('title', {}, l).textContent = (k === 'planned_start' ? 'Planowany start projektu ' : 'Planowany koniec projektu ') + data.project[k]; }
      });
      var tx = (today - start) * px + px / 2;
      var tl = svg('line', { x1: tx, x2: tx, y1: 0, y2: height, class: 'g-today' }, staticLayer);
      svg('title', {}, tl).textContent = 'Dzisiaj ' + data.today;
      drawWindow();
    }
    function drawWindow() {
      clear(bgLayer); clear(rowLayer); clear(linkLayer); clear(spacer);
      var list = st.list, top = body.scrollTop, n = list.length;
      var first = Math.max(0, Math.floor(top / ROW) - 6), last = Math.min(n, first + Math.ceil(body.clientHeight / ROW) + 14);
      var width = (end - start) * st.px, px = st.px;
      for (var i = first; i < last; i++) {
        var it = list[i], y = i * ROW;
        var name = html('div', 'g-name', null, spacer);
        name.style.top = y + 'px'; name.style.height = ROW + 'px';
        name.dataset.index = i;
        name.tabIndex = 0;
        name.setAttribute('role', 'listitem');
        if (it.type === 'group') {
          name.classList.add('g-group');
          name.setAttribute('aria-expanded', String(!st.collapsed[it.g]));
          html('span', 'g-caret', st.collapsed[it.g] ? '▸' : '▾', name);
          html('span', 'g-t', it.g, name);
          if (it.late) html('span', 'g-flag', it.late + ' po terminie', name);
          html('span', 'g-count', String(it.count), name);
          svg('rect', { x: 0, y: y, width: width, height: ROW, class: 'g-band' }, bgLayer);
          if (it.a && st.collapsed[it.g]) {
            var gx = X(it.a), gw = Math.max(X(it.b) + px - gx, 3);
            svg('title', {}, svg('rect', { x: gx, y: y + ROW / 2 - 3, width: gw, height: 6, rx: 2, class: 'g-sum' }, rowLayer)).textContent = it.g + ': ' + it.a + ' → ' + it.b;
          }
          continue;
        }
        if (it.type === 'extra') name.classList.add('g-app');
        if (st.sel === i) { name.classList.add('sel'); svg('rect', { x: 0, y: y, width: width, height: ROW, class: 'g-sel' }, bgLayer); }
        else if (i % 2) svg('rect', { x: 0, y: y, width: width, height: ROW, class: 'g-alt' }, bgLayer);
        html('span', 'g-dot tone-' + it.c, null, name).setAttribute('aria-hidden', 'true');
        html('span', 'g-id', it.id, name);
        html('span', 'g-t', it.t, name);
        name.setAttribute('aria-label', it.id + ' ' + it.t + ', ' + (TONE_LABEL[it.c] || '') + (it.b ? ', termin ' + it.b : ', bez dat'));
        var tip = it.id + ' · ' + it.t + ' · ' + (TONE_LABEL[it.c] || '') + (it.a ? ' · ' + it.a + ' → ' + it.b : it.b ? ' · ' + it.b : '');
        var mid = y + ROW / 2, shape = null, crit = st.crit && critical[it.id] ? ' crit' : '';
        if (it.k === 'bar') {
          var x1 = X(it.a), x2 = X(it.b) + px;
          shape = svg('rect', { x: x1, y: y + 6, width: Math.max(x2 - x1, 3), height: ROW - 12, rx: 3, class: 'g-bar tone-' + it.c + crit, 'data-index': i }, rowLayer);
        } else if (it.k === 'point' || it.k === 'mark') {
          var cx = X(it.b || it.a) + px / 2;
          if (it.k === 'mark' || it.m) shape = svg('path', { d: 'M' + cx + ',' + (mid - 7) + ' L' + (cx + 7) + ',' + mid + ' L' + cx + ',' + (mid + 7) + ' L' + (cx - 7) + ',' + mid + ' z', class: 'g-diamond tone-' + it.c, 'data-index': i }, rowLayer);
          else shape = svg('circle', { cx: cx, cy: mid, r: 6, class: 'g-point tone-' + it.c + crit, 'data-index': i }, rowLayer);
          if (it.e) svg('circle', { cx: cx, cy: mid, r: 9, class: 'g-err' }, rowLayer);
        }
        if (it.e && it.k === 'bar') svg('rect', { x: X(it.a) - 2, y: y + 4, width: Math.max(X(it.b) + px - X(it.a), 3) + 4, height: ROW - 8, rx: 4, class: 'g-err' }, rowLayer);
        if (shape) svg('title', {}, shape).textContent = tip + (it.e ? ' · ' + it.e : '');
        if (it.as) {
          var ax1 = X(it.as), ax2 = it.af ? X(it.af) + px : (it.s !== 'DONE' ? (today - start + 1) * px : ax1 + px);
          var act = svg('rect', { x: ax1, y: y + ROW - 5, width: Math.max(ax2 - ax1, 2), height: 3, class: 'g-actual' }, rowLayer);
          svg('title', {}, act).textContent = 'Rzeczywiste: ' + it.as + ' → ' + (it.af || (it.s !== 'DONE' ? 'w toku' : '—'));
        }
      }
      if (!st.links) return;
      var drawn = 0;
      for (var k = 0; k < data.links.length && drawn < 600; k++) {
        var a = st.index[data.links[k][0] + '|task'], b = st.index[data.links[k][1] + '|task'];
        if (a === undefined || b === undefined) continue;
        if ((a < first && b < first) || (a >= last && b >= last)) continue;
        var ra = st.list[a], rb = st.list[b];
        var ex = ra.k === 'bar' ? X(ra.b) + px : ra.b ? X(ra.b) + px / 2 + 6 : null;
        var sx = rb.k === 'bar' ? X(rb.a) : rb.b ? X(rb.b) + px / 2 - 7 : null;
        if (ex === null || sx === null) continue;
        // a link to a far row is drawn only to the edge of the window: a dashed path of tens of thousands of pixels cost 386 ms a frame
        var lowY = first * ROW - 3 * ROW, highY = last * ROW + 3 * ROW, clamp = function (y) { return Math.max(lowY, Math.min(highY, y)); };
        var ya = clamp(a * ROW + ROW / 2), yb = clamp(b * ROW + ROW / 2), reaches = b >= first - 3 && b <= last + 2, isCrit = st.crit && critical[ra.id] && critical[rb.id], out = ex + 7, into = sx - 9;
        // room between the bars: one elbow; otherwise around, in the gap between the rows, and into the bar from its left side
        var gap = yb > ya ? ya + ROW / 2 : ya - ROW / 2;
        var d = into >= out ? 'M' + ex + ',' + ya + ' H' + out + ' V' + yb + ' H' + (sx - 1)
          : 'M' + ex + ',' + ya + ' H' + out + ' V' + gap + ' H' + into + ' V' + yb + ' H' + (sx - 1);
        var early = rb.k === 'bar' && ra.b && rb.a && rb.a <= ra.b && ra.s !== 'DONE';
        var link = svg('path', { d: d, class: 'g-link' + (isCrit ? ' crit' : '') + (early ? ' early' : '') }, linkLayer);
        if (reaches) link.setAttribute('marker-end', 'url(#g-arrow)');
        svg('title', {}, link).textContent = rb.id + ' zależy od ' + ra.id + (early ? ' — plan startu ' + rb.a + ' nie później niż koniec poprzednika ' + ra.b : '');
        drawn++;
      }
    }
    var detail = $('#gantt-detail');
    function showDetail(i) {
      var it = st.list[i];
      if (!it || it.type === 'group' || !detail) return;
      st.sel = i; drawWindow();
      $('[data-detail-title]', detail).textContent = it.id + ' · ' + it.t;
      var fields = it.type === 'mark' ? { 'Rodzaj': it.g, 'Data': it.b, 'Stan': lbl(it.s), 'Kolor': TONE_LABEL[it.c], 'Źródło (fakt)': it.src } : {
        'Dział / grupa': it.g, 'Osoba': it.o || 'brak', 'Status': lbl(it.s), 'Gotowość': lbl(it.r), 'Kolor': TONE_LABEL[it.c], 'Termin': it.d || 'brak',
        'Plan: start': it.ps, 'Plan: koniec': it.pf, 'Rzeczywisty start': it.as, 'Rzeczywisty koniec': it.af,
        'Kamień milowy': it.m ? 'tak' : '', 'Ścieżka krytyczna': critical[it.id] ? 'tak' : '', 'Zapas (dni kalendarzowe)': it.fl !== undefined ? String(it.fl) : '', 'Czeka na': it.w, 'Źródło zadania (fakt)': it.src,
        'Źródło dat planu': it.psrc, 'Błąd danych': it.e
      };
      detailList($('[data-detail-body]', detail), fields);
      var base = '/p/' + pid;
      var key = encodeURIComponent(it.id);
      links($('[data-detail-links]', detail), it.type === 'task' ? [['Otwórz zadanie', base + '/project#task-' + key], ['Analiza wpływu', base + '/impact?kind=task&key=' + key], ['Powiązania', base + '/flow?view=tasks&focus=' + encodeURIComponent(it.g)]]
        : it.type === 'extra' ? [['Otwórz zadanie dodatkowe', base + '/extra-tasks/' + key]]
          : it.kind === 'delivery' ? [['Materiały', base + '/materials#mat-' + key], ['Analiza wpływu', base + '/impact?kind=material&key=' + key]]
            : it.kind === 'handoff' ? [['Dokumentacja', base + '/documents'], ['Analiza wpływu', base + '/impact?kind=handoff&key=' + key]] : [['Testy FAT/SAT', base + '/tests']]);
      detail.hidden = false;
    }
    function activate(i) {
      var it = st.list[i];
      if (!it) return;
      if (it.type === 'group') { st.collapsed[it.g] = !st.collapsed[it.g]; render(); return; }
      showDetail(i);
    }
    spacer.addEventListener('click', function (e) { var n = e.target.closest('.g-name'); if (n) activate(+n.dataset.index); });
    spacer.addEventListener('keydown', function (e) {
      var n = e.target.closest('.g-name');
      if (!n) return;
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activate(+n.dataset.index); }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        var next = +n.dataset.index + (e.key === 'ArrowDown' ? 1 : -1);
        if (next < 0 || next >= st.list.length) return;
        body.scrollTop = Math.max(0, Math.min(body.scrollTop, next * ROW - 2 * ROW, body.scrollTop + 1e9));
        if (next * ROW > body.scrollTop + body.clientHeight - 2 * ROW) body.scrollTop = next * ROW - body.clientHeight + 3 * ROW;
        drawWindow();
        var el = $('.g-name[data-index="' + next + '"]', spacer);
        if (el) el.focus();
      }
    });
    chart.addEventListener('click', function (e) {
      var r = chart.getBoundingClientRect();
      activate(Math.floor((e.clientY - r.top) / ROW));
    });
    var pending = false;
    body.addEventListener('scroll', function () {
      names.scrollTop = body.scrollTop;
      axisWrap.scrollLeft = body.scrollLeft;
      if (!pending) { pending = true; requestAnimationFrame(function () { pending = false; drawWindow(); }); }
    });
    names.addEventListener('wheel', function (e) { body.scrollTop += e.deltaY; e.preventDefault(); }, { passive: false });
    $$('[data-scale]', card).forEach(function (b) { b.addEventListener('click', function () { setScale(b.dataset.scale); scrollToday(); }); });
    function scrollToday() { body.scrollLeft = Math.max(0, (today - start) * st.px - body.clientWidth / 3); }
    var todayBtn = $('[data-today]', card);
    if (todayBtn) todayBtn.addEventListener('click', scrollToday);
    function onFilter() {
      st.owner = $('[data-filter-owner]', card).value;
      st.tone = $('[data-filter-tone]', card).value;
      st.text = $('[data-filter-text]', card).value.trim().toLowerCase();
      st.sel = null; render();
    }
    ['[data-filter-owner]', '[data-filter-tone]'].forEach(function (s) { $(s, card).addEventListener('change', onFilter); });
    $('[data-filter-text]', card).addEventListener('input', onFilter);
    $('[data-show-links]', card).addEventListener('change', function (e) { st.links = e.target.checked; render(); });
    $('[data-show-critical]', card).addEventListener('change', function (e) { st.crit = e.target.checked; drawWindow(); });
    $('[data-collapse-all]', card).addEventListener('click', function () { order.forEach(function (g) { st.collapsed[g] = true; }); render(); });
    $('[data-expand-all]', card).addEventListener('click', function () { st.collapsed = {}; render(); });
    if (detail) $('[data-detail-close]', detail).addEventListener('click', function () { detail.hidden = true; st.sel = null; drawWindow(); });
    window.addEventListener('resize', function () { if (st.scale === 'fit') setScale('fit'); else drawWindow(); });
    setScale((end - start) > 400 ? 'month' : (end - start) > 120 ? 'week' : 'fit');
    scrollToday();
  }
  var gcard = $('[data-gantt]');
  if (gcard) initGantt(gcard);

  /* ================================= relation map ================================= */
  var TONE = { ok: 'done', info: 'planned', warn: 'risk', danger: 'late', neutral: 'waiting' };
  function trunc(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; }
  function initMap(box) {
    var dataEl = $('#map-data');
    if (!dataEl) return;
    var model = JSON.parse(dataEl.textContent);
    if (!model.nodes || !model.nodes.length) return;
    var pid = encodeURIComponent(box.dataset.project);
    var W = 190, H = 54, GX = 104, GY = 22, PAD = 24;
    var byId = {}, out = {}, inc = {};
    model.nodes.forEach(function (n) { byId[n.id] = n; out[n.id] = []; inc[n.id] = 0; });
    var edges = model.edges.filter(function (e) { return byId[e.s] && byId[e.t] && e.s !== e.t; });
    edges.forEach(function (e) { out[e.s].push(e.t); inc[e.t]++; });
    var rank = {}, queue = model.nodes.filter(function (n) { return !inc[n.id]; }).map(function (n) { return n.id; }), seen = {};
    model.nodes.forEach(function (n) { rank[n.id] = 0; });
    var left = Object.assign({}, inc);
    while (queue.length) {
      var id = queue.shift(); seen[id] = true;
      out[id].forEach(function (t) { rank[t] = Math.max(rank[t], rank[id] + 1); if (--left[t] === 0) queue.push(t); });
    }
    var maxRank = 0;
    Object.keys(rank).forEach(function (k) { if (seen[k]) maxRank = Math.max(maxRank, rank[k]); });
    model.nodes.forEach(function (n) { if (!seen[n.id]) rank[n.id] = maxRank + 1; });  // nodes in a cycle: last column
    var cols = {};
    model.nodes.forEach(function (n) { (cols[rank[n.id]] = cols[rank[n.id]] || []).push(n); });
    var pos = {}, maxRows = 0;
    Object.keys(cols).map(Number).sort(function (a, b) { return a - b; }).forEach(function (c, ci) {
      cols[c].sort(function (a, b) { return String(a.group || '').localeCompare(String(b.group || '')) || String(a.label).localeCompare(String(b.label)); });
      maxRows = Math.max(maxRows, cols[c].length);
      cols[c].forEach(function (n, ri) { pos[n.id] = { x: PAD + ci * (W + GX), y: PAD + ri * (H + GY) }; });
    });
    clear(box);
    var root = svg('svg', { role: 'group', 'aria-label': 'Mapa powiązań' }, box);
    var defs = svg('defs', {}, root);
    ['done', 'planned', 'risk', 'late', 'waiting'].forEach(function (t) {
      var m = svg('marker', { id: 'm-arr-' + t, viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 11, markerHeight: 11, markerUnits: 'userSpaceOnUse', orient: 'auto' }, defs);
      svg('path', { d: 'M0,0 L10,5 L0,10 z', class: 'tone-' + t }, m);
    });
    var view = svg('g', {}, root), edgeLayer = svg('g', {}, view), nodeLayer = svg('g', {}, view);
    var edgeEls = [], nodeEls = {}, pairs = {};
    edges.forEach(function (e) { var k = e.s + '\u0001' + e.t; (pairs[k] = pairs[k] || []).push(e); });
    edges.forEach(function (e) {
      var a = pos[e.s], b = pos[e.t], tone = TONE[e.tone] || 'waiting';
      var same = pairs[e.s + '\u0001' + e.t], shift = (same.indexOf(e) - (same.length - 1) / 2) * 14;  // several relations of one pair: side by side
      var x1 = a.x + W, y1 = a.y + H / 2 + shift, x2 = b.x, y2 = b.y + H / 2 + shift, d;
      if (x2 > x1) {
        var cx = (x1 + x2) / 2;
        d = 'M' + x1 + ',' + y1 + ' C' + cx + ',' + y1 + ' ' + cx + ',' + y2 + ' ' + x2 + ',' + y2;
      } else if (a.x === b.x) {  // the same column: around on the right side, into the node from the right
        var bow = x1 + 34 + Math.min(40, Math.abs(y2 - y1) / 12);
        d = 'M' + x1 + ',' + y1 + ' C' + bow + ',' + y1 + ' ' + bow + ',' + y2 + ' ' + x1 + ',' + y2;
      } else {  // back to an earlier column (a cycle): below both nodes, into the node from the left
        var low = Math.max(a.y, b.y) + H + 16 + Math.abs(shift), l = x2 - 26;
        d = 'M' + x1 + ',' + y1 + ' C' + (x1 + 40) + ',' + y1 + ' ' + (x1 + 40) + ',' + low + ' ' + (x1 - 10) + ',' + low + ' H' + (x2 + 10)
          + ' C' + l + ',' + low + ' ' + l + ',' + y2 + ' ' + x2 + ',' + y2;
      }
      var p = svg('path', { d: d, class: 'm-edge ' + e.kind + ' tone-' + tone, 'marker-end': 'url(#m-arr-' + tone + ')' }, edgeLayer);
      svg('title', {}, p).textContent = e.label || '';
      edgeEls.push({ el: p, e: e });
    });
    model.nodes.forEach(function (n) {
      var g = svg('g', { class: 'm-node' + (n.mine ? ' mine' : ''), transform: 'translate(' + pos[n.id].x + ' ' + pos[n.id].y + ')', tabindex: 0, role: 'button',
        'aria-label': n.label + (n.sub ? ', ' + n.sub : '') }, nodeLayer);
      svg('rect', { class: 'm-box', width: W, height: H, rx: 8 }, g);
      svg('rect', { class: 'm-band tone-' + (TONE[n.tone] || 'waiting'), width: 5, height: H - 2, x: 1, y: 1, rx: 2 }, g);
      svg('text', { class: 'm-label', x: 14, y: 22 }, g).textContent = trunc(n.label, 22);
      svg('text', { class: 'm-sub', x: 14, y: 40 }, g).textContent = trunc(n.sub, 27);
      svg('title', {}, g).textContent = n.label + (n.sub ? ' — ' + n.sub : '');
      g.addEventListener('click', function (ev) { ev.stopPropagation(); select(n.id); });
      g.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); select(n.id); } });
      nodeEls[n.id] = g;
    });
    var panel = $('.map-detail');
    var tf = { x: 0, y: 0, k: 1 };
    function apply() { view.setAttribute('transform', 'translate(' + tf.x + ' ' + tf.y + ') scale(' + tf.k + ')'); }
    var width = PAD * 2 + Object.keys(cols).length * (W + GX) - GX, height = PAD * 2 + maxRows * (H + GY) - GY;
    box.style.height = Math.max(260, Math.min(height * 1.1 + 20, Math.round(window.innerHeight * 0.62))) + 'px';  // a small map takes a small card
    function fit() {
      var cw = box.clientWidth || 800, ch = box.clientHeight || 500;
      tf.k = Math.max(0.3, Math.min(1.1, Math.min(cw / width, ch / height)));
      tf.x = (cw - width * tf.k) / 2; tf.y = Math.max(0, (ch - height * tf.k) / 2);
      apply();
    }
    function zoom(f, cx, cy) {
      var k = Math.max(0.25, Math.min(2.5, tf.k * f));
      cx = cx === undefined ? box.clientWidth / 2 : cx; cy = cy === undefined ? box.clientHeight / 2 : cy;
      tf.x = cx - (cx - tf.x) * k / tf.k; tf.y = cy - (cy - tf.y) * k / tf.k; tf.k = k; apply();
    }
    var blockedOnly = false, selected = null;
    function paint() {
      var keep = null;
      if (selected) {
        keep = {}; keep[selected] = true;
        edges.forEach(function (e) { if (e.s === selected) keep[e.t] = true; if (e.t === selected) keep[e.s] = true; });
      }
      edgeEls.forEach(function (x) {
        var dim = (keep && !(x.e.s === selected || x.e.t === selected)) || (blockedOnly && x.e.tone !== 'danger');
        x.el.classList.toggle('m-dim', !!dim);
      });
      Object.keys(nodeEls).forEach(function (id) {
        var n = byId[id];
        var hot = !blockedOnly || n.tone === 'danger' || edges.some(function (e) { return e.tone === 'danger' && (e.s === id || e.t === id); });
        nodeEls[id].classList.toggle('m-dim', !!((keep && !keep[id]) || !hot));
        nodeEls[id].classList.toggle('sel', id === selected);
      });
    }
    function select(id) {
      selected = id; paint();
      if (!panel) return;
      var n = byId[id];
      $('[data-map-title]', panel).textContent = n.label;
      $('[data-map-hint]', panel).textContent = n.sub || '';
      var fields = Object.assign({}, n.detail || {});
      var ins = edges.filter(function (e) { return e.t === id; }), outs = edges.filter(function (e) { return e.s === id; });
      var uniq = function (list) { return list.filter(function (x, i) { return list.indexOf(x) === i; }); };
      if (ins.length) fields['Potrzebuje od'] = uniq(ins.map(function (e) { return byId[e.s].label; })).join(', ');
      if (outs.length) fields['Czekają na to'] = uniq(outs.map(function (e) { return byId[e.t].label; })).join(', ');
      var rel = ins.concat(outs).filter(function (e) { return e.tone === 'danger' || e.tone === 'warn'; }).map(function (e) { return e.label; });
      if (rel.length) fields['Do wyjaśnienia'] = uniq(rel).slice(0, 4).join('; ');
      detailList($('[data-map-body]', panel), fields);
      var base = '/p/' + pid + '/flow';
      links($('[data-map-links]', panel), [
        ['Otwórz rekord', n.href || ''], ['Analiza wpływu', n.impact || ''],
        n.kind === 'department' && n.focus ? ['Zadania działu', base + '?view=tasks&focus=' + encodeURIComponent(n.focus)] : ['', ''],
        (n.kind === 'document' || n.kind === 'device') && n.focus ? ['Pokaż powiązania', base + '?view=documents&focus=' + encodeURIComponent(n.focus)] : ['', '']]);
    }
    function unselect() {
      selected = null; paint();
      if (!panel) return;
      $('[data-map-title]', panel).textContent = 'Szczegóły';
      $('[data-map-hint]', panel).textContent = 'Wybierz element mapy.';
      clear($('[data-map-body]', panel)); clear($('[data-map-links]', panel));
    }
    root.addEventListener('click', unselect);
    box.addEventListener('wheel', function (e) { e.preventDefault(); var r = box.getBoundingClientRect(); zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - r.left, e.clientY - r.top); }, { passive: false });
    var drag = null;
    box.addEventListener('pointerdown', function (e) { if (e.target.closest('.m-node')) return; drag = { x: e.clientX, y: e.clientY, tx: tf.x, ty: tf.y }; box.setPointerCapture(e.pointerId); });
    box.addEventListener('pointermove', function (e) { if (!drag) return; tf.x = drag.tx + e.clientX - drag.x; tf.y = drag.ty + e.clientY - drag.y; apply(); });
    box.addEventListener('pointerup', function () { drag = null; });
    box.addEventListener('keydown', function (e) {
      var step = 40, moves = { ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] };
      if (e.target !== box) return;
      if (moves[e.key]) { e.preventDefault(); tf.x += moves[e.key][0]; tf.y += moves[e.key][1]; apply(); }
      if (e.key === '+' || e.key === '=') zoom(1.15);
      if (e.key === '-') zoom(1 / 1.15);
      if (e.key === 'Escape') unselect();
    });
    $$('[data-map-zoom]').forEach(function (b) {
      b.addEventListener('click', function () { var a = b.dataset.mapZoom; if (a === 'fit') fit(); else zoom(a === 'in' ? 1.2 : 1 / 1.2); });
    });
    var bo = $('[data-map-blocked]');
    if (bo) bo.addEventListener('change', function () { blockedOnly = bo.checked; paint(); });
    $$('[data-map-reset]').forEach(function (b) { b.addEventListener('click', function () { if (bo) { bo.checked = false; blockedOnly = false; } unselect(); fit(); }); });
    fit();
    window.addEventListener('resize', fit);
  }
  var mbox = $('[data-map]');
  if (mbox) initMap(mbox);
})();
