/* Jellyfin TV page: plain ES2017, no framework, for old TV browsers. Remote control only (arrows / OK / Back). */
(function () {
  'use strict';

  var API = '/tv/api/';
  var app = document.getElementById('app');
  var video = document.getElementById('video');
  var state = {
    token: 0,          // incremented on every navigation; stale async work checks it
    overlay: null,     // open chooser {cancel}
    player: false,
    hls: null,
    itemId: null,
    osdTimer: null,
    session: null,     // active playback session reported to Jellyfin
    reportTimer: null,
    qc: null,          // running Quick Connect sign-in {stopped, timer}
    toastTimer: null,
    currentHash: null,
    lastFocus: {}
  };

  // ---------- helpers ----------
  function $(id) { return document.getElementById(id); }

  function randomId() {
    var s = '';
    for (var i = 0; i < 32; i++) s += Math.floor(Math.random() * 16).toString(16);
    return s;  // crypto.randomUUID needs https, so not used
  }

  var sid = null;
  try { sid = localStorage.getItem('jmsx_id'); } catch (e) { /* ignore */ }
  if (!sid) {
    sid = randomId();
    try { localStorage.setItem('jmsx_id', sid); } catch (e) { /* ignore */ }
  }

  function el(tag, props, children) {
    var node = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) { node[k] = props[k]; });
    (children || []).forEach(function (c) { node.appendChild(c); });
    return node;
  }

  function focusable(node) {
    node.tabIndex = 0;
    node.setAttribute('data-f', '1');
    return node;
  }

  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

  function toast(msg, ms) {
    var t = $('toast');
    t.textContent = msg;
    t.classList.remove('hidden');
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(function () { t.classList.add('hidden'); }, ms || 3500);
  }

  async function api(path, params, method, body) {
    var q = new URLSearchParams(Object.assign({ id: sid }, params || {})).toString();
    var res = await fetch(API + path + '?' + q, {
      method: method || 'GET',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined
    });
    var data = null;
    try { data = await res.json(); } catch (e) { /* no body */ }
    if (!res.ok) {
      var err = new Error(typeof (data && data.detail) === 'string' ? data.detail : 'Error ' + res.status);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function go(path) { location.hash = '#/' + path; }

  function fmt(sec) {
    if (!isFinite(sec)) return '--:--';
    sec = Math.floor(sec);
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    var two = function (n) { return (n < 10 ? '0' : '') + n; };
    return (h ? h + ':' + two(m) : m) + ':' + two(s);
  }

  // ---------- spatial navigation ----------
  function focusables(scope) {
    var nodes = Array.prototype.slice.call(scope.querySelectorAll('[data-f]'));
    return nodes.filter(function (n) { return n.offsetParent !== null; });
  }

  function move(dir, scope) {
    var list = focusables(scope);
    var cur = document.activeElement;
    if (!cur || list.indexOf(cur) === -1) {
      if (list.length) list[0].focus();
      return;
    }
    var r = cur.getBoundingClientRect();
    var cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    var best = null, bestScore = Infinity;
    list.forEach(function (n) {
      if (n === cur) return;
      var b = n.getBoundingClientRect();
      var dx = b.left + b.width / 2 - cx, dy = b.top + b.height / 2 - cy;
      var primary, secondary;
      if (dir === 'left' && dx < -1) { primary = -dx; secondary = Math.abs(dy); }
      else if (dir === 'right' && dx > 1) { primary = dx; secondary = Math.abs(dy); }
      else if (dir === 'up' && dy < -1) { primary = -dy; secondary = Math.abs(dx); }
      else if (dir === 'down' && dy > 1) { primary = dy; secondary = Math.abs(dx); }
      else return;
      var score = primary + secondary * 3;
      if (score < bestScore) { bestScore = score; best = n; }
    });
    if (best) {
      best.focus();
      best.scrollIntoView({ block: 'center', inline: 'nearest' });
    }
  }

  function isBack(e) {
    var k = e.key, c = e.keyCode;
    return k === 'Backspace' || k === 'Escape' || k === 'XF86Back' || k === 'BrowserBack' ||
      c === 8 || c === 27 || c === 461 || c === 10009 || c === 413;
  }

  function onKey(e) {
    var k = e.key;
    var inInput = e.target && e.target.tagName === 'INPUT';

    if (state.overlay) {                      // chooser open
      e.preventDefault();
      if (k === 'ArrowUp') move('up', $('chooser'));
      else if (k === 'ArrowDown') move('down', $('chooser'));
      else if (k === 'Enter') { if (document.activeElement) document.activeElement.click(); }
      else if (isBack(e)) state.overlay.cancel();
      return;
    }
    if (state.qc && isBack(e)) { e.preventDefault(); cancelQuickConnect(); return; }
    if (state.player) { playerKey(e); return; }

    if (k === 'ArrowUp' || k === 'ArrowDown' || (!inInput && (k === 'ArrowLeft' || k === 'ArrowRight'))) {
      e.preventDefault();
      move(k.replace('Arrow', '').toLowerCase(), app);
    } else if (k === 'Enter') {
      if (!inInput && e.target && e.target.getAttribute && e.target.getAttribute('data-f')) {
        e.preventDefault();
        e.target.click();
      }
    } else if (isBack(e) && !inInput) {
      e.preventDefault();
      history.back();
    }
  }

  // ---------- chooser ----------
  function choose(title, options) {
    return new Promise(function (resolve) {
      var list = $('chooser-list');
      $('chooser-title').textContent = title;
      clear(list);

      function close(value) {
        state.overlay = null;
        $('chooser').classList.add('hidden');
        resolve(value || null);
      }

      options.forEach(function (o) {
        var b = focusable(el('div', { className: 'btn', textContent: o.label }));
        b.addEventListener('click', function () { close(o); });
        list.appendChild(b);
      });
      state.overlay = { cancel: function () { close(null); } };
      $('chooser').classList.remove('hidden');
      var first = list.firstChild;
      if (first) first.focus();
    });
  }

  // ---------- screens ----------
  function card(c, onOpen) {
    var thumb = el('div', { className: 'thumb' });
    function noImage() { thumb.appendChild(el('div', { className: 'noimg', textContent: c.title })); }
    if (c.image) {
      var img = el('img', { alt: '' });
      img.onerror = function () { if (img.parentNode) img.parentNode.removeChild(img); noImage(); };
      img.src = c.image;
      thumb.appendChild(img);
    } else {
      noImage();
    }
    var caption = el('div', { className: 'caption' }, [
      el('div', { className: 't', textContent: c.title }),
      el('div', { className: 's', textContent: c.subtitle || '' })
    ]);
    if (c.progress) {
      var fill = el('div', { className: 'progfill' });
      fill.style.width = c.progress + '%';
      thumb.appendChild(el('div', { className: 'prog' }, [fill]));
    }
    var node = focusable(el('div', { className: 'card' }, [thumb, caption]));
    node.setAttribute('data-key', c.id);
    node.addEventListener('click', onOpen);
    return node;
  }

  function button(label, onClick) {
    var b = focusable(el('div', { className: 'btn', textContent: label }));
    b.addEventListener('click', onClick);
    return b;
  }

  function screen(title) {
    clear(app);
    app.appendChild(el('h1', { textContent: title }));
  }

  function restoreFocus() {
    var key = state.lastFocus[state.currentHash];
    var target = key ? app.querySelector('[data-key="' + key + '"]') : null;
    if (!target) target = focusables(app)[0];
    if (target) { target.focus(); target.scrollIntoView({ block: 'center' }); }
  }

  function showError(err, retry) {
    screen('Something went wrong');
    app.appendChild(el('div', { className: 'error', textContent: err.message || String(err) }));
    app.appendChild(button('Retry', retry));
    app.appendChild(button('Back', function () { history.back(); }));
    restoreFocus();
  }

  function loginScreen(st) {
    screen('Log in to Jellyfin');
    var server = el('input', { className: 'field', type: 'text', value: st.server_url || '', placeholder: 'http://192.168.0.232:8096' });
    var user = el('input', { className: 'field', type: 'text', placeholder: 'Username' });
    var pass = el('input', { className: 'field', type: 'password', placeholder: 'Password' });
    [server, user, pass].forEach(focusable);
    var errorBox = el('div', { className: 'error' });

    if (!st.fixed_server) {
      app.appendChild(el('label', { textContent: 'Server address' }));
      app.appendChild(server);
    }
    app.appendChild(el('label', { textContent: 'Username' }));
    app.appendChild(user);
    app.appendChild(el('label', { textContent: 'Password' }));
    app.appendChild(pass);
    app.appendChild(errorBox);
    app.appendChild(button('Sign in with a code (Quick Connect)', function () {
      quickConnectScreen(st, server.value);
    }));
    app.appendChild(button('Log in', async function () {
      errorBox.textContent = 'Logging in...';
      try {
        await api('login', {}, 'POST', { server_url: server.value, username: user.value, password: pass.value });
        route();
      } catch (err) {
        errorBox.textContent = err.message;
      }
    }));
    restoreFocus();
  }

  // ---------- Quick Connect (sign in with a code approved on another device) ----------
  function stopQuickConnect() {
    if (state.qc) { state.qc.stopped = true; clearTimeout(state.qc.timer); state.qc = null; }
  }

  function cancelQuickConnect() {
    stopQuickConnect();
    route();
  }

  async function quickConnectScreen(st, serverValue) {
    stopQuickConnect();
    screen('Sign in with a code');
    var status = el('div', { className: 'qc-steps', textContent: 'Requesting a code...' });
    app.appendChild(status);
    app.appendChild(button('Cancel', cancelQuickConnect));
    restoreFocus();

    var qc = state.qc = { stopped: false, timer: null };
    function fail(message) {
      if (qc.stopped) return;
      stopQuickConnect();
      status.className = 'error';
      status.textContent = message;
    }

    var started;
    try {
      started = await api('qc/start', {}, 'POST', { server_url: serverValue });
    } catch (err) { fail(err.message); return; }
    if (qc.stopped) return;

    var code = String(started.code);
    clear(app);
    app.appendChild(el('h1', { textContent: 'Sign in with a code' }));
    app.appendChild(el('div', { className: 'qc-code', textContent: code.replace(/(\d{3})(?=\d)/, '$1 ') }));
    app.appendChild(el('div', { className: 'qc-steps', textContent:
      'On your phone or computer open Jellyfin, go to your profile > Quick Connect and enter this code.' }));
    status = el('div', { className: 'qc-steps', textContent: 'Waiting for approval...' });
    app.appendChild(status);
    app.appendChild(button('Cancel', cancelQuickConnect));
    restoreFocus();

    var startedAt = Date.now();
    (function poll() {
      if (qc.stopped) return;
      if (Date.now() - startedAt > 10 * 60 * 1000) { fail('The code expired. Cancel and start again.'); return; }
      api('qc/poll', {}, 'POST').then(function (r) {
        if (qc.stopped) return;
        if (r.status === 'ok') { stopQuickConnect(); route(); }
        else qc.timer = setTimeout(poll, 3000);
      }).catch(function (err) { fail(err.message); });
    })();
  }

  async function homeScreen(my) {
    var st = await api('status');
    if (my !== state.token) return;
    if (!st.logged_in) { loginScreen(st); return; }

    var data = await api('views');
    var empty = { items: [] };   // these two rows are optional: never block the home screen on them
    var resumeData = await api('resume').catch(function () { return empty; });
    var nextData = await api('nextup').catch(function () { return empty; });
    if (my !== state.token) return;
    screen('Jellyfin');

    var seen = {};
    function addRow(title, items) {
      items = items.filter(function (c) { if (seen[c.id]) return false; seen[c.id] = true; return true; });
      if (!items.length) return;
      app.appendChild(el('h2', { textContent: title }));
      var row = el('div', { className: 'grid wide' });
      items.forEach(function (c) {
        c.wide = true;
        row.appendChild(card(c, function () { go('play/' + c.id); }));
      });
      app.appendChild(row);
    }
    addRow('Continue watching', resumeData.items);
    addRow('Next up', nextData.items);
    app.appendChild(el('h2', { textContent: 'Libraries' }));

    var grid = el('div', { className: 'grid wide' });
    data.items.forEach(function (c) {
      c.wide = true;
      grid.appendChild(card(c, function () { go('browse/' + c.id + '/0'); }));
    });
    app.appendChild(grid);
    app.appendChild(el('div', { className: 'row' }));
    app.appendChild(button('Forget audio/subtitle choice', async function () {
      await api('reset_prefs', {}, 'POST');
      toast('Audio/subtitle choice cleared');
    }));
    app.appendChild(button('Log out', async function () {
      await api('logout', {}, 'POST');
      route();
    }));
    restoreFocus();
  }

  async function browseScreen(id, start, my) {
    var data = await api('items', { parent: id, start: start });
    if (my !== state.token) return;
    screen(data.title || 'Library');
    if (!data.items.length) {
      app.appendChild(el('div', { className: 'error', textContent: 'Nothing here.' }));
      return;
    }
    var wide = data.items.every(function (c) { return c.wide; });
    var grid = el('div', { className: wide ? 'grid wide' : 'grid' });
    data.items.forEach(function (c) {
      grid.appendChild(card(c, function () {
        go((c.type === 'folder' ? 'browse/' : 'play/') + c.id + (c.type === 'folder' ? '/0' : ''));
      }));
    });
    app.appendChild(grid);
    if (data.next !== null && data.next !== undefined) {
      app.appendChild(el('div', { className: 'row' }));
      app.appendChild(button('More...', function () { go('browse/' + id + '/' + data.next); }));
    }
    restoreFocus();
  }

  // ---------- player ----------
  function updateOsd() {
    var d = video.duration, t = video.currentTime || 0;
    $('osd-fill').style.width = (isFinite(d) && d > 0 ? (t / d) * 100 : 0) + '%';
    $('osd-time').textContent = fmt(t) + ' / ' + fmt(d) + (video.paused ? '   (paused)' : '');
  }

  function showOsd() {
    $('osd').classList.remove('hidden');
    updateOsd();
    clearTimeout(state.osdTimer);
    state.osdTimer = setTimeout(function () {
      if (!video.paused) $('osd').classList.add('hidden');
    }, 4000);
  }

  // Tell Jellyfin where we are, so the position is saved on the server (resume works on every device)
  function reportState(kind, position) {
    var s = state.session;
    if (!s) return Promise.resolve();
    var body = {
      item_id: s.item_id, media_source_id: s.media_source_id, play_session_id: s.play_session_id,
      position_seconds: position !== undefined ? position : (video.currentTime || 0),
      paused: video.paused, audio: s.audio, sub: s.sub
    };
    return fetch(API + 'report?id=' + encodeURIComponent(sid) + '&kind=' + kind, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body), keepalive: true
    }).catch(function () { /* never interrupt playback */ });
  }

  function destroyPlayer() {
    if (state.session) { reportState('stop'); state.session = null; }   // before the video element is reset
    clearInterval(state.reportTimer);
    if (state.hls) { state.hls.destroy(); state.hls = null; }
    video.pause();
    video.removeAttribute('src');
    try { video.load(); } catch (e) { /* ignore */ }
    video.style.display = 'none';
    $('osd').classList.add('hidden');
    clearTimeout(state.osdTimer);
  }

  function stopPlayer() {
    state.player = false;
    destroyPlayer();
    if (state.overlay) state.overlay.cancel();
  }

  function playerError(msg) {
    toast(msg, 8000);
    $('osd').classList.remove('hidden');
  }

  function attach(url, title, startSec, session) {
    destroyPlayer();
    video.style.display = 'block';
    $('osd-title').textContent = title;
    showOsd();

    if (window.Hls && window.Hls.isSupported()) {
      // Small buffers keep memory low on TVs
      var hls = new window.Hls({
        startPosition: startSec > 0 ? startSec : -1,
        maxBufferLength: 30, maxMaxBufferLength: 60,
        maxBufferSize: 40 * 1000 * 1000, backBufferLength: 20
      });
      state.hls = hls;
      hls.on(window.Hls.Events.ERROR, function (ev, data) {
        if (data && data.fatal) playerError('Playback error: ' + data.type + ' / ' + data.details);
      });
      hls.loadSource(url);
      hls.attachMedia(video);
    } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
      video.src = url;
      if (startSec > 0) {
        video.addEventListener('loadedmetadata', function once() {
          video.removeEventListener('loadedmetadata', once);
          video.currentTime = startSec;
        });
      }
    } else {
      playerError('This browser cannot play HLS (hls.js did not load - is the TV online?)');
      return;
    }
    var p = video.play();
    if (p && p.catch) p.catch(function () { /* autoplay blocked: press OK */ });

    state.session = session;
    reportState('start', startSec || 0);
    state.reportTimer = setInterval(function () { reportState('progress'); }, 10000);
  }

  // opts.askResume: offer "Resume" when Jellyfin has a saved position (first call only)
  // opts.restart:   called while a video is already playing (track change); Back then keeps playing
  async function startPlayback(id, params, startSec, my, opts) {
    opts = opts || {};
    var res = await api('play', Object.assign({ item_id: id }, params));
    if (my !== state.token) return;

    if (opts.askResume) {
      opts.askResume = false;
      var left = res.resume_seconds || 0;
      if (left >= 30 && (!res.duration_seconds || left < res.duration_seconds - 30)) {
        var r = await choose('Continue watching', [
          { label: 'Resume from ' + fmt(left), start: left },
          { label: 'Start from the beginning', start: 0 }
        ]);
        if (my !== state.token) return;
        if (!r) { history.back(); return; }
        startSec = r.start;
      }
    }

    if (res.choose) {
      var picked = await choose(res.choose.title, res.choose.options);
      if (my !== state.token) return;
      if (!picked) { if (opts.restart) video.play(); else history.back(); return; }
      return startPlayback(id, Object.assign({}, params, picked.params), startSec, my, opts);
    }

    attach(res.url, res.title, startSec, {
      item_id: id, media_source_id: res.media_source_id, play_session_id: res.play_session_id,
      audio: res.audio, sub: res.sub
    });
  }

  async function playScreen(id, my) {
    clear(app);
    state.player = true;
    state.itemId = id;
    toast('Loading...', 60000);
    await startPlayback(id, {}, 0, my, { askResume: true });
    $('toast').classList.add('hidden');
  }

  async function openTrackMenu() {
    var my = state.token, id = state.itemId, t = video.currentTime || 0;
    video.pause();
    var tr;
    try { tr = await api('tracks', { item_id: id }); }
    catch (err) { toast(err.message); video.play(); return; }

    if (tr.audio.length <= 1 && !tr.subtitles.length) {
      toast('No other audio or subtitle tracks');
      video.play();
      return;
    }
    var params = {};
    if (tr.audio.length > 1) {
      var a = await choose('Audio', tr.audio.map(function (x) { return { label: x.label, params: { audio: x.index } }; }));
      if (my !== state.token) return;
      if (!a) { video.play(); return; }
      Object.assign(params, a.params);
    }
    if (tr.subtitles.length) {
      var opts = [{ label: 'No subtitles', params: { sub: -1 } }].concat(
        tr.subtitles.map(function (x) { return { label: x.label, params: { sub: x.index } }; }));
      var s = await choose('Subtitles', opts);
      if (my !== state.token) return;
      if (!s) { video.play(); return; }
      Object.assign(params, s.params);
    }
    try { await startPlayback(id, params, t, my, { restart: true }); }
    catch (err) { toast(err.message); }
  }

  function seek(delta) {
    if (!isFinite(video.duration)) return;
    video.currentTime = Math.max(0, Math.min(video.duration - 2, (video.currentTime || 0) + delta));
    showOsd();
  }

  function playerKey(e) {
    var k = e.key, c = e.keyCode;
    e.preventDefault();
    if (k === 'Enter' || k === ' ' || k === 'MediaPlayPause' || c === 179 || c === 415 || c === 19) {
      if (video.paused) video.play(); else video.pause();
      showOsd();
    } else if (k === 'ArrowRight' || k === 'MediaFastForward' || c === 417) seek(10);
    else if (k === 'ArrowLeft' || k === 'MediaRewind' || c === 412) seek(-10);
    else if (k === 'ArrowUp') showOsd();
    else if (k === 'ArrowDown') openTrackMenu();
    else if (isBack(e)) history.back();
  }

  video.addEventListener('timeupdate', function () {
    if (!$('osd').classList.contains('hidden')) updateOsd();
  });
  video.addEventListener('pause', function () { reportState('progress'); });
  video.addEventListener('play', function () { reportState('progress'); });
  video.addEventListener('seeked', function () { reportState('progress'); });

  async function onEnded() {
    var my = state.token, id = state.itemId, s = state.session;
    clearInterval(state.reportTimer);
    if (s) { await reportState('stop'); if (state.session === s) state.session = null; }   // marks it as watched
    var next = null;
    try { next = (await api('next', { item_id: id })).next; } catch (err) { /* no next episode */ }
    if (my !== state.token) return;
    if (!next) { history.back(); return; }
    var pick = await choose('Up next: ' + next.title, [
      { label: 'Play next episode', again: true },
      { label: 'Back to list', again: false }
    ]);
    if (my !== state.token) return;
    if (pick && pick.again) location.replace('#/play/' + next.id);   // replace: Back still returns to the list
    else history.back();
  }
  video.addEventListener('ended', onEnded);
  window.addEventListener('pagehide', function () { if (state.session) reportState('stop'); });
  video.addEventListener('error', function () { playerError('The video could not be played'); });

  // ---------- router ----------
  function route() {
    var my = ++state.token;
    stopPlayer();
    stopQuickConnect();
    state.currentHash = location.hash || '#/';
    var parts = state.currentHash.replace(/^#\/?/, '').split('/');
    var run;
    if (parts[0] === 'browse' && parts[1]) run = browseScreen(parts[1], parseInt(parts[2] || '0', 10) || 0, my);
    else if (parts[0] === 'play' && parts[1]) run = playScreen(parts[1], my);
    else run = homeScreen(my);

    run.catch(function (err) {
      if (my !== state.token) return;
      state.player = false;          // so the error/login screens accept normal navigation keys
      destroyPlayer();
      $('toast').classList.add('hidden');
      if (err.status === 401) {
        api('status').then(function (st) { loginScreen(st); }).catch(function (e2) { showError(e2, route); });
      } else {
        showError(err, route);
      }
    });
  }

  window.addEventListener('hashchange', function () {
    // remember the focused card of the screen we are leaving
    var active = document.activeElement;
    if (state.currentHash && active && active.getAttribute && active.getAttribute('data-key')) {
      state.lastFocus[state.currentHash] = active.getAttribute('data-key');
    }
    route();
  });
  document.addEventListener('keydown', onKey);
  route();
})();
