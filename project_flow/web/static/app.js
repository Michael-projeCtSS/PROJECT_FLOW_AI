/* ProjectFlow AI — progressive enhancement only (every page works without JS). Data is inserted as text only. */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var store = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) { /* ignore */ } }
  };

  /* theme */
  $$('[data-action="theme"]').forEach(function (b) {
    b.addEventListener('click', function () {
      var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', next);
      store.set('pf-theme', next);
    });
  });
  $$('[data-theme-set]').forEach(function (b) {
    b.addEventListener('click', function () {
      document.documentElement.setAttribute('data-theme', b.dataset.themeSet);
      store.set('pf-theme', b.dataset.themeSet);
    });
  });

  /* Sprint 10: isolated demo only — fill the login form with a listed account (the form is still submitted normally) */
  $$('[data-demo-fill]').forEach(function (b) {
    b.addEventListener('click', function () {
      var u = $('#username'), p = $('#password');
      if (!u || !p) return;
      u.value = b.getAttribute('data-username');
      p.value = b.getAttribute('data-password');
      var submit = u.form && u.form.querySelector('button[type="submit"]');
      if (submit) submit.focus();
    });
  });

  /* sidebar */
  var app = $('#app');
  if (app && store.get('pf-collapsed') === '1') app.classList.add('collapsed');
  $$('[data-action="collapse"]').forEach(function (b) {
    b.addEventListener('click', function () {
      app.classList.toggle('collapsed');
      b.setAttribute('aria-expanded', String(!app.classList.contains('collapsed')));
      store.set('pf-collapsed', app.classList.contains('collapsed') ? '1' : '0');
    });
  });
  $$('[data-action="nav-toggle"]').forEach(function (b) {
    b.addEventListener('click', function () { app.classList.toggle('nav-open'); });
  });
  $$('select[data-autosubmit]').forEach(function (s) { s.addEventListener('change', function () { s.form.submit(); }); });

  document.addEventListener('keydown', function (e) {
    var tag = (document.activeElement && document.activeElement.tagName) || '';
    if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(tag)) {
      var q = $('.search input');
      if (q) { e.preventDefault(); q.focus(); }
    }
    if (e.key === 'Escape') { closeDrawer(); if (app) app.classList.remove('nav-open'); }
  });

  /* tables: text + select filters, sortable headers */
  $$('[data-table]').forEach(function (wrap) {
    var table = $('table', wrap);
    if (!table) return;
    var filters = $$('[data-filter]', wrap);
    var rows = function () { return $$('tbody tr', table); };
    function apply() {
      var text = (($('[data-filter="text"]', wrap) || {}).value || '').toLowerCase();
      var shown = 0;
      rows().forEach(function (r) {
        var ok = !text || r.textContent.toLowerCase().indexOf(text) >= 0;
        filters.forEach(function (f) {
          if (f.dataset.filter !== 'text' && f.value && r.dataset[f.dataset.filter] !== f.value) ok = false;
        });
        r.hidden = !ok;
        if (ok) shown += 1;
      });
      var empty = $('[data-empty]', wrap); if (empty) empty.hidden = shown > 0;
      var count = $('[data-count]', wrap); if (count) count.textContent = String(shown);
    }
    filters.forEach(function (f) { f.addEventListener('input', apply); f.addEventListener('change', apply); });
    $$('th[data-sort]', table).forEach(function (th) {
      th.tabIndex = 0;
      function sort() {
        var col = Array.prototype.indexOf.call(th.parentNode.children, th);
        var asc = th.getAttribute('aria-sort') !== 'ascending';
        $$('th[data-sort]', table).forEach(function (h) { h.removeAttribute('aria-sort'); });
        th.setAttribute('aria-sort', asc ? 'ascending' : 'descending');
        var body = $('tbody', table);
        rows().sort(function (a, b) {
          var x = a.children[col], y = b.children[col];
          var vx = ((x && (x.dataset.value || x.textContent)) || '').trim();
          var vy = ((y && (y.dataset.value || y.textContent)) || '').trim();
          return (asc ? 1 : -1) * vx.localeCompare(vy, 'pl', { numeric: true });
        }).forEach(function (r) { body.appendChild(r); });
      }
      th.addEventListener('click', sort);
      th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); sort(); } });
    });
    apply();
  });

  /* detail drawer */
  var drawer = $('#drawer');
  function openDrawer(title, fields) {
    if (!drawer) return;
    $('[data-drawer-title]', drawer).textContent = title;
    var dl = $('dl', drawer);
    while (dl.firstChild) dl.removeChild(dl.firstChild);
    Object.keys(fields).forEach(function (k) {
      var v = fields[k];
      if (v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length)) return;
      var dt = document.createElement('dt'); dt.textContent = k;
      var dd = document.createElement('dd'); dd.textContent = Array.isArray(v) ? v.join(', ') : String(v);
      dl.appendChild(dt); dl.appendChild(dd);
    });
    drawer.classList.add('open');
    drawer.setAttribute('aria-hidden', 'false');
    var close = $('.drawer-close', drawer); if (close) close.focus();
  }
  function closeDrawer() {
    if (drawer && drawer.classList.contains('open')) { drawer.classList.remove('open'); drawer.setAttribute('aria-hidden', 'true'); }
  }
  $$('[data-detail]').forEach(function (el) {
    el.tabIndex = 0;
    function open() { try { openDrawer(el.dataset.detailTitle || 'Szczegóły', JSON.parse(el.dataset.detail)); } catch (e) { /* ignore */ } }
    el.addEventListener('click', function (e) { if (!e.target.closest('a, button')) open(); });
    el.addEventListener('keydown', function (e) { if (e.key === 'Enter') open(); });
  });
  $$('.drawer-close').forEach(function (b) { b.addEventListener('click', closeDrawer); });

  /* confirmation dialog */
  $$('form[data-confirm]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      var dlg = $('#confirm');
      if (!dlg || !dlg.showModal || form.dataset.confirmed) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      var button = e.submitter;
      $('[data-confirm-text]', dlg).textContent = form.dataset.confirm;
      dlg.returnValue = '';  // Esc keeps the previous value: an earlier "ok" must never confirm the next question
      dlg.showModal();
      dlg.addEventListener('close', function () {
        if (dlg.returnValue !== 'ok') return;
        form.dataset.confirmed = '1';
        if (form.requestSubmit) form.requestSubmit(button || undefined); else form.submit();  // keeps the value of the pressed button
      }, { once: true });
    });
  });

  /* a form is sent once: a double click or an impatient second click does nothing (the server checks on its own) */
  function release(form) { form.removeAttribute('data-sent'); form.removeAttribute('data-confirmed'); }
  $$('form[method="post"]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (e.defaultPrevented) return;
      if (form.dataset.sent) { e.preventDefault(); return; }
      form.dataset.sent = '1';
      setTimeout(function () { release(form); }, 8000);  // e.g. a download: the page stays
    });
  });
  window.addEventListener('pageshow', function () { $$('form[data-sent]').forEach(release); });

  /* copy text locators (never opened automatically) */
  $$('[data-copy]').forEach(function (b) {
    b.addEventListener('click', function () {
      if (!navigator.clipboard) return;
      navigator.clipboard.writeText(b.dataset.copy).then(function () {
        b.setAttribute('data-tip', 'Skopiowano');
        setTimeout(function () { b.setAttribute('data-tip', 'Kopiuj lokalizator'); }, 1400);
      });
    });
  });

  /* information flow diagram (data from the backend, rendered as SVG) */
  var source = $('#flow-data');
  if (source) renderFlow(JSON.parse(source.textContent));

  function renderFlow(graph) {
    var canvas = $('#flow-canvas');
    if (!canvas || !graph || !graph.nodes) return;
    var NS = 'http://www.w3.org/2000/svg';
    var PALETTE = ['#4263EB', '#19A88A', '#7048E8', '#D9480F', '#1C7ED6', '#C2255C', '#2B8A3E', '#5C677D'];  // = .tone-0..7
    var TONE = { ACCEPTED: 'ok', DONE: 'ok', READY: 'info', PENDING: 'warn', WAITING: 'warn', REJECTED: 'danger', BLOCKED: 'danger' };
    var LABEL = { ACCEPTED: 'Potwierdzone', DONE: 'Spełnione', READY: 'Do potwierdzenia', PENDING: 'Oczekuje na rezultat',
                  WAITING: 'Oczekuje', REJECTED: 'Odrzucone', BLOCKED: 'Zablokowane' };
    var TASK = { TODO: 'do zrobienia', IN_PROGRESS: 'w realizacji', DONE: 'zakończone', BLOCKED: 'zablokowane',
                 READY: 'gotowe do startu', WAITING: 'oczekuje', AT_RISK: 'zagrożone' };
    var state = { status: 'all', kind: 'all', selected: null };
    // Horizontal ranks from a topological traversal. Cycles are placed in a final layer.
    var ids = graph.nodes.map(function(n) {return n.id;}), rank = Object.create(null), incoming = Object.create(null), outgoing = Object.create(null);
    ids.forEach(function(id){rank[id]=0;incoming[id]=0;outgoing[id]=[];});
    graph.edges.forEach(function(e){if (Object.hasOwn(incoming,e.target) && Object.hasOwn(outgoing,e.source)){incoming[e.target]++;outgoing[e.source].push(e.target);}});
    var queue = ids.filter(function(id){return incoming[id]===0;}), visited = new Set();
    while(queue.length){var id=queue.shift();visited.add(id);outgoing[id].forEach(function(next){rank[next]=Math.max(rank[next],rank[id]+1);if(--incoming[next]===0)queue.push(next);});}
    var finalRank = Math.max(0,...ids.filter(function(id){return visited.has(id);}).map(function(id){return rank[id];}))+1;
    ids.forEach(function(id){if(!visited.has(id))rank[id]=finalRank;});
    var layers=Object.create(null);ids.forEach(function(id){(layers[rank[id]]=layers[rank[id]]||[]).push(id);});
    var cols=Object.keys(layers).map(Number).sort(function(a,b){return a-b;});
    var W=224,H=70,GX=64,GY=34,PAD=24,SIDE=32,RAIL=45;
    var maxRows=Math.max(1,...cols.map(function(c){return layers[c].length;}));
    var width=Math.max(280,PAD*2+cols.length*W+Math.max(0,cols.length-1)*GX+SIDE);
    var height=PAD*2+maxRows*H+(maxRows-1)*GY+RAIL*2;
    var pos=Object.create(null);
    cols.forEach(function(c,ci){var col=layers[c],offset=(height-(col.length*H+(col.length-1)*GY))/2;
      col.forEach(function(id,ri){pos[id]={x:PAD+ci*(W+GX),y:offset+ri*(H+GY)};});});
    var svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', 'Diagram przepływu informacji między działami');
    var defs = document.createElementNS(NS, 'defs');
    ['ok', 'info', 'warn', 'danger'].forEach(function (tone) {
      var m = document.createElementNS(NS, 'marker');
      m.setAttribute('id', 'arrow-' + tone); m.setAttribute('viewBox', '0 0 10 10'); m.setAttribute('refX', '9'); m.setAttribute('refY', '5');
      m.setAttribute('markerWidth', '7'); m.setAttribute('markerHeight', '7'); m.setAttribute('orient', 'auto-start-reverse');
      var p = document.createElementNS(NS, 'path'); p.setAttribute('d', 'M0 0 10 5 0 10z'); p.setAttribute('class', 'flow-arrow ' + tone);
      m.appendChild(p); defs.appendChild(m);
    });
    svg.appendChild(defs);
    var edgeLayer = document.createElementNS(NS, 'g'), nodeLayer = document.createElementNS(NS, 'g');
    svg.appendChild(edgeLayer); svg.appendChild(nodeLayer);
    var edgeEls = [];
    graph.edges.forEach(function (e, idx) {
      var a = pos[e.source], b = pos[e.target];
      if (!a || !b) return;
      var tone = TONE[e.status] || 'info';
      var spread=(idx%5-2)*6,d;
      var y1=a.y+H/2+spread,y2=b.y+H/2+spread;
      if (b.x>a.x && b.x-a.x < W+GX+1) {
        var x1=a.x+W,x2=b.x-3,m=(x1+x2)/2;
        d='M'+x1+' '+y1+' C'+m+' '+y1+' '+m+' '+y2+' '+x2+' '+y2;
      } else if(b.x>a.x){
        var sx=a.x+W,tx=b.x-3,rail=14+(idx%5)*6,exit=sx+14+(idx%4)*7,entry=tx-14-(idx%4)*7;
        d='M'+sx+' '+y1+' H'+exit+' V'+rail+' H'+entry+' V'+y2+' H'+tx;
      } else if(a.x===b.x){
        var lane=a.x+W+16+(idx%4)*5;
        if(a===b){d='M'+(a.x+W)+' '+(a.y+18)+' H'+lane+' V'+(a.y+H-18)+' H'+(a.x+W+3);}
        else {d='M'+(a.x+W)+' '+y1+' H'+lane+' V'+y2+' H'+(b.x+W+3);}
      } else {
        var rail=height-14-(idx%5)*6,exit=a.x+W+12+(idx%4)*5,entry=b.x-12-(idx%4)*5;
        d='M'+(a.x+W)+' '+y1+' H'+exit+' V'+rail+' H'+entry+' V'+y2+' H'+(b.x-3);
      }
      var g = document.createElementNS(NS, 'g');
      var hit = document.createElementNS(NS, 'path'); hit.setAttribute('d', d); hit.setAttribute('class', 'flow-edge-hit');
      var path = document.createElementNS(NS, 'path'); path.setAttribute('d', d);
      path.setAttribute('class', 'flow-edge ' + tone + (e.kind === 'dependency' ? ' dep' : ''));
      path.setAttribute('marker-end', 'url(#arrow-' + tone + ')');
      var title = document.createElementNS(NS, 'title');
      title.textContent = e.source + ' → ' + e.target + ' · ' + (e.kind === 'handoff' ? 'przekazanie ' : 'zależności ') + e.label + ' · ' + (LABEL[e.status] || e.status);
      g.appendChild(title); g.appendChild(hit); g.appendChild(path);
      g.addEventListener('click', function () { select({ edge: e }); });
      edgeLayer.appendChild(g);
      edgeEls.push({ data: e, el: g });
    });
    var nodeEls = [];
    graph.nodes.forEach(function (n) {
      var p = pos[n.id], g = document.createElementNS(NS, 'g');
      g.setAttribute('class', 'flow-node' + (n.mine ? ' mine' : ''));
      g.setAttribute('transform', 'translate(' + p.x + ' ' + p.y + ')');
      g.setAttribute('tabindex', '0'); g.setAttribute('role', 'button');
      g.setAttribute('aria-label', n.open === null ? n.label + ', dział współpracujący' : n.label + ', otwarte zadania: ' + n.open + ', zablokowane: ' + n.blocked);
      var rect = document.createElementNS(NS, 'rect'); rect.setAttribute('width', W); rect.setAttribute('height', H); rect.setAttribute('rx', 12);
      var badge = document.createElementNS(NS, 'rect'); badge.setAttribute('x', 12); badge.setAttribute('y', 16); badge.setAttribute('width', 32); badge.setAttribute('height', 32); badge.setAttribute('rx', 8);
      badge.setAttribute('class', 'tone-' + (n.label.split('').reduce(function (s, c) { return s + c.charCodeAt(0); }, 0) % 8));
      badge.setAttribute('fill', PALETTE[n.label.split('').reduce(function (s, c) { return s + c.charCodeAt(0); }, 0) % 8]);
      var initials = document.createElementNS(NS, 'text'); initials.setAttribute('x', 28); initials.setAttribute('y', 37); initials.setAttribute('text-anchor', 'middle');
      initials.setAttribute('class', 'initials');
      initials.textContent = n.label.split(/\s+/).slice(0, 2).map(function (w) { return w.charAt(0); }).join('').toUpperCase();
      var name = document.createElementNS(NS, 'text'); name.setAttribute('x', 56); name.setAttribute('y', 27); name.setAttribute('class','pf-node-name');
      var words=n.label.split(/\s+/),lines=[''];
      words.forEach(function(word){var last=lines.length-1;if(lines[last] && (lines[last]+' '+word).length>19 && lines.length<2)lines.push(word);else lines[last]+=(lines[last]?' ':'')+word;});
      lines.forEach(function(line,i){var t=document.createElementNS(NS,'tspan');t.setAttribute('x',56);t.setAttribute('y',lines.length===1?27:19+i*16);t.textContent=line.length>21?line.slice(0,20)+'…':line;name.appendChild(t);});
      var nodeTitle=document.createElementNS(NS,'title'); nodeTitle.textContent=n.label;g.appendChild(nodeTitle);
      var meta = document.createElementNS(NS, 'text'); meta.setAttribute('x', 56); meta.setAttribute('y', lines.length > 1 ? 54 : 46); meta.setAttribute('class', 'meta');
      meta.textContent = n.open === null ? 'dział współpracujący' : n.open + ' otwarte' + (n.blocked ? ' · ' + n.blocked + ' zablok.' : '');
      g.appendChild(rect); g.appendChild(badge); g.appendChild(initials); g.appendChild(name); g.appendChild(meta);
      g.addEventListener('click', function () { select({ node: n }); });
      g.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); select({ node: n }); } });
      nodeLayer.appendChild(g);
      nodeEls.push({ data: n, el: g, badge: badge });
    });
    while (canvas.firstChild) canvas.removeChild(canvas.firstChild);
    canvas.appendChild(svg);
    var zoom = null;
    function setZoom(value){
      zoom=value; svg.classList.toggle('pf-fit',value===null);
      svg.setAttribute('width',value===null?'100%':String(Math.round(width*value)));
      var label=document.querySelector('[data-pf-zoom-label]');if(label)label.textContent=value===null?'Dopasowanie':Math.round(value*100)+'%';
      if(value===null){canvas.scrollLeft=0;canvas.scrollTop=0;}
    }
    setZoom(null);
    document.querySelectorAll('[data-pf-zoom]').forEach(function(b){b.addEventListener('click',function(){
      var current=zoom===null?canvas.clientWidth/width:zoom;
      if(b.dataset.pfZoom==='fit')setZoom(null);else if(b.dataset.pfZoom==='reset')setZoom(1);
      else setZoom(Math.max(.3,Math.min(2,current*(b.dataset.pfZoom==='in'?1.25:.8))));
    });});


    function visible(e) {
      var okStatus = state.status === 'all' || (state.status === 'open' ? ['ACCEPTED', 'DONE'].indexOf(e.status) < 0 : e.status === state.status);
      return okStatus && (state.kind === 'all' || e.kind === state.kind);
    }
    function refresh() {
      var sel = state.selected;
      edgeEls.forEach(function (x) {
        var related = !sel || (sel.node ? (x.data.source === sel.node.id || x.data.target === sel.node.id) : x.data === sel.edge);
        x.el.classList.toggle('pf-flow-hidden', !visible(x.data));
        x.el.classList.toggle('dim', !related);
      });
      nodeEls.forEach(function (x) {
        var related = !sel || (sel.node ? x.data === sel.node || edgeEls.some(function (y) {
          return visible(y.data) && ((y.data.source === sel.node.id && y.data.target === x.data.id) || (y.data.target === sel.node.id && y.data.source === x.data.id));
        }) : (x.data.id === sel.edge.source || x.data.id === sel.edge.target));
        x.el.classList.toggle('dim', !related);
        x.el.classList.toggle('selected', !!(sel && sel.node === x.data));
      });
      details(sel);
    }
    function select(target) {
      var same = state.selected && ((target.node && state.selected.node === target.node) || (target.edge && state.selected.edge === target.edge));
      state.selected = same ? null : target;
      refresh();
    }
    function li(text, sub, tone) {
      var item = document.createElement('li');
      var mark = document.createElement('span'); mark.className = 'attention-mark ' + (tone || '');
      var body = document.createElement('div'); body.className = 'grow';
      var t = document.createElement('div'); t.className = 'title'; t.textContent = text;
      var s = document.createElement('div'); s.className = 'sub'; s.textContent = sub;
      body.appendChild(t); body.appendChild(s); item.appendChild(mark); item.appendChild(body);
      return item;
    }
    function details(sel) {
      var title = $('#flow-detail-title'), list = $('#flow-detail-list'), hint = $('#flow-detail-hint');
      if (!title || !list) return;
      while (list.firstChild) list.removeChild(list.firstChild);
      if (!sel) { title.textContent = 'Szczegóły'; hint.hidden = false; return; }
      hint.hidden = true;
      var edges = sel.node ? edgeEls.map(function (x) { return x.data; }).filter(function (e) { return visible(e) && (e.source === sel.node.id || e.target === sel.node.id); }) : [sel.edge];
      title.textContent = sel.node ? sel.node.label : sel.edge.source + ' → ' + sel.edge.target;
      if (!edges.length) list.appendChild(li('Brak powiązań dla wybranych filtrów', '', ''));
      edges.forEach(function (e) {
        var dir = sel.node ? (e.target === sel.node.id ? 'Czeka na: ' + e.source : 'Czeka dział: ' + e.target) : (e.kind === 'handoff' ? 'Przekazanie' : 'Zależności zadań');
        list.appendChild(li(dir + ' · ' + e.label, (LABEL[e.status] || e.status) + (e.kind === 'dependency' ? ' · zależność' : ' · przekazanie'), TONE[e.status]));
        (e.items || []).forEach(function (it) {
          var text = it.handoff_id ? it.handoff_id + ' · ' + (it.doc_id || it.source_task_id) + (it.revision ? ' rev. ' + it.revision : '')
                                   : it.from_task + ' ' + (it.from_title || '') + ' → ' + it.to_task + ' ' + (it.to_title || '');
          var sub = it.handoff_id ? (it.due_date ? 'termin ' + it.due_date : '') + (it.reject_reason ? ' · powód: ' + it.reject_reason : '')
                                  : 'poprzednik: ' + (TASK[it.from_status] || it.from_status) + ' · następnik: ' + (TASK[it.to_readiness] || it.to_readiness);
          list.appendChild(li(text, sub, ''));
        });
      });
    }
    $$('[data-flow-status]').forEach(function (b) {
      b.addEventListener('click', function () {
        state.status = b.dataset.flowStatus;
        $$('[data-flow-status]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
        refresh();
      });
    });
    $$('[data-flow-kind]').forEach(function (b) {
      b.addEventListener('click', function () {
        state.kind = b.dataset.flowKind;
        $$('[data-flow-kind]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
        refresh();
      });
    });
    refresh();
  }
})();
