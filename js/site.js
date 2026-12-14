(function () {
  'use strict';

  var CONTACT_EMAIL = 'pedro@bombridgegroup.com';

  // Mobile nav toggle
  var toggle = document.querySelector('.nav-toggle');
  var nav = document.getElementById('site-nav');
  if (toggle && nav) {
    toggle.addEventListener('click', function () {
      var open = nav.classList.toggle('open');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    nav.addEventListener('click', function (e) {
      if (e.target.tagName === 'A') {
        nav.classList.remove('open');
        toggle.setAttribute('aria-expanded', 'false');
      }
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && nav.classList.contains('open')) {
        nav.classList.remove('open');
        toggle.setAttribute('aria-expanded', 'false');
        toggle.focus();
      }
    });
  }

  // Header dropdowns: open on click, close on outside click, Escape or picking an item
  document.querySelectorAll('.nav-dd').forEach(function (dd) {
    var btn = dd.querySelector('.nav-dd-toggle');
    var panel = btn && document.getElementById(btn.getAttribute('aria-controls'));
    if (!panel) return;
    var set = function (open) {
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      panel.hidden = !open;
    };
    btn.addEventListener('click', function () { set(panel.hidden); });
    document.addEventListener('click', function (e) { if (!dd.contains(e.target)) set(false); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !panel.hidden) { set(false); btn.focus(); }
    });
    panel.addEventListener('click', function (e) { if (e.target.closest('a')) set(false); });
  });

  // Problem card accordions
  document.querySelectorAll('.prob-toggle').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var body = document.getElementById(btn.getAttribute('aria-controls'));
      var expanded = btn.getAttribute('aria-expanded') === 'true';
      btn.setAttribute('aria-expanded', expanded ? 'false' : 'true');
      btn.textContent = expanded ? '＋ EXPAND' : '－ COLLAPSE';
      if (body) body.hidden = expanded;
    });
  });

  // Where an enquiry came from, with no cookies: an Insights article remembers itself for this tab
  // (sessionStorage), and the home page also accepts ?src=<value>. The pre-filled email then ends with "Source: <value>".
  var SRC_RE = /^[a-z0-9:_-]{1,80}$/;
  var SRC_KEY = 'bbg-src';
  var insight = document.querySelector('[data-insight-src]');
  if (insight && SRC_RE.test(insight.getAttribute('data-insight-src') || '')) {
    try { sessionStorage.setItem(SRC_KEY, insight.getAttribute('data-insight-src')); } catch (err) { /* storage blocked */ }
  }
  var enquirySource = function () {
    var v = null;
    try { v = new URLSearchParams(window.location.search).get('src'); } catch (err) { v = null; }
    if (!v || !SRC_RE.test(v)) {
      try { v = sessionStorage.getItem(SRC_KEY); } catch (err) { v = null; }
    }
    return v && SRC_RE.test(v) ? v : null;
  };

  // Contact form: opens a pre-filled email, nothing is stored or sent from the page
  var form = document.getElementById('connectForm');
  var status = document.getElementById('formStatus');
  if (form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      if (!form.reportValidity()) return;
      var v = function (id) { return (document.getElementById(id) || {}).value || ''; };
      var subject = '48-Hour Benchmark Request, ' + (v('f-company') || v('f-name') || 'New enquiry');
      var lines = [
        'Name: ' + v('f-name'),
        'Email: ' + v('f-email'),
        'Company: ' + (v('f-company') || '-'),
        'Situation: ' + v('f-stage'),
        '',
        v('f-msg') || '(No additional details provided)',
        '',
        'Requesting the 48-hour zero-risk cost & lead-time benchmark.'
      ];
      var source = enquirySource();
      if (source) lines.push('Source: ' + source);
      var body = lines.join('\n');
      if (status) status.hidden = false;
      window.location.href = 'mailto:' + CONTACT_EMAIL +
        '?subject=' + encodeURIComponent(subject) +
        '&body=' + encodeURIComponent(body);
    });
  }

  // Copy email
  var copyBtn = document.getElementById('copyEmail');
  if (copyBtn) {
    copyBtn.addEventListener('click', function () {
      var done = function () {
        copyBtn.textContent = 'COPIED ✓';
        setTimeout(function () { copyBtn.textContent = 'COPY EMAIL'; }, 2200);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(CONTACT_EMAIL).then(done, function () {
          copyBtn.textContent = CONTACT_EMAIL;
        });
      } else {
        copyBtn.textContent = CONTACT_EMAIL;
      }
    });
  }
})();

(function () {
  'use strict';
  if (window.__bomViewsStarted) return;
  var local = /^(localhost|127\.0\.0\.1)$/.test(location.hostname);
  var override = local && document.documentElement.getAttribute('data-analytics-endpoint');
  if (!override && !/^(www\.)?bombridgegroup\.com$/.test(location.hostname)) return;
  if (navigator.doNotTrack === '1' || navigator.globalPrivacyControl) return;
  if (!window.crypto || !crypto.randomUUID) return;
  window.__bomViewsStarted = true;
  var endpoint = override || 'https://team.bombridgegroup.com/api/analytics/view';
  var pageId = crypto.randomUUID();
  var path = location.pathname.replace(/index\.html$/, '');
  if (!path.endsWith('/')) path += '/';
  var pageSent = false;
  function send(event, target) {
    fetch(endpoint, { method: 'POST', credentials: 'omit', mode: 'cors', keepalive: true,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: pageId, path: path, event: event, target: target || '' })
    }).catch(function () {});
  }
  function pageView() {
    if (document.visibilityState === 'visible' && !pageSent) { pageSent = true; send('page'); }
  }
  pageView();
  if (!window.IntersectionObserver) { document.addEventListener('visibilitychange', pageView); return; }
  var states = new Map();
  var observer = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      var state = states.get(entry.target);
      state.visible = entry.isIntersecting && entry.intersectionRatio >= 0.5;
      schedule(state, entry.target);
    });
  }, { threshold: [0, 0.5] });
  function schedule(state, element) {
    clearTimeout(state.timer);
    if (!state.sent && state.visible && document.visibilityState === 'visible') {
      state.timer = setTimeout(function () {
        if (state.visible && document.visibilityState === 'visible') {
          state.sent = true; send('infographic', state.id); observer.unobserve(element);
        }
      }, 1000);
    }
  }
  document.querySelectorAll('.insight-infographic img').forEach(function (el, i) {
    if (i >= 20) return;
    states.set(el, { id: 'infographic-' + (i + 1), visible: false, sent: false, timer: null });
    observer.observe(el);
  });
  document.addEventListener('visibilitychange', function () {
    pageView(); states.forEach(function (state, el) { schedule(state, el); });
  });
})();
