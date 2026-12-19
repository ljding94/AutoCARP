/* AutoCARP saved-run visual inspector. No dependencies; file:// safe. */
(function () {
  'use strict';

  var scriptURL = document.currentScript && document.currentScript.src;
  if (!scriptURL) return;
  var visualBase = new URL('.', scriptURL).href;
  var reportBase = new URL('../', visualBase).href;
  var W = window;
  var manifest = W.AutoCARPRunManifest || null;
  var palette = [];
  var cases = [];
  var byId = Object.create(null);
  var assetPromises = Object.create(null);
  var panels = [];
  var dialog = null;
  var lastFocus = null;
  var linkedCamera = true;
  var camera = {yaw: -0.55, pitch: 0.38, zoom: 1};
  var reducedMotion = W.matchMedia && W.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var playBothButton = null;
  var compareStatus = null;
  var openedFromHash = false;
  var active = false;

  var MODES = {
    'Fresh simulation': 'Fresh simulation',
    'Provided input analysis': 'Provided input analysis',
    'Replay workflow': 'Replay workflow',
    'Scope control': 'Scope control'
  };

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function button(label, className, onClick) {
    var b = el('button', className || 'ac-visual-button', label);
    b.type = 'button';
    if (onClick) b.addEventListener('click', onClick);
    return b;
  }

  function svgIcon(pathData) {
    var s = el('span', 'ac-visual-icon');
    s.setAttribute('aria-hidden', 'true');
    s.textContent = pathData;
    return s;
  }

  function safeText(value, fallback) {
    if (value === null || value === undefined || value === '') return fallback || '—';
    return String(value);
  }

  function formatTime(value) {
    if (!Number.isFinite(Number(value))) return '—';
    var n = Number(value);
    if (Math.abs(n) >= 100) return n.toFixed(0) + ' ms';
    if (Math.abs(n) >= 10) return n.toFixed(1).replace(/\.0$/, '') + ' ms';
    return n.toFixed(2).replace(/0+$/, '').replace(/\.$/, '') + ' ms';
  }

  function formatNumber(value) {
    if (typeof value === 'number' && Number.isFinite(value)) {
      if (Number.isInteger(value)) return String(value);
      return String(Number(value.toPrecision(6)));
    }
    return String(value);
  }

  function displayValue(value) {
    if (value === null || value === undefined) return 'Not reported';
    if (typeof value === 'boolean') return value ? 'Yes' : 'No';
    if (Array.isArray(value)) return value.map(displayValue).join(', ');
    if (typeof value === 'object') {
      try { return JSON.stringify(value); } catch (e) { return String(value); }
    }
    return formatNumber(value);
  }

  function resolveURL(url, base) {
    if (!url) return '';
    try { return new URL(url, base || reportBase).href; } catch (e) { return String(url); }
  }

  function assetURL(id) {
    var entry = manifest && manifest.assets && manifest.assets[id];
    if (!entry || !entry.url) return '';
    return resolveURL(entry.url, visualBase);
  }

  function evidenceURL(url) {
    return resolveURL(url, reportBase);
  }

  function loadAsset(id) {
    if (!id) return Promise.reject(new Error('No visual asset is registered for this run.'));
    if (assetPromises[id]) return assetPromises[id];
    var entry = manifest && manifest.assets && manifest.assets[id];
    if (!entry) return Promise.reject(new Error('Visual asset metadata is missing.'));
    assetPromises[id] = new Promise(function (resolve, reject) {
      var done = false;
      var timer = setTimeout(function () {
        if (done) return;
        done = true;
        reject(new Error('Timed out loading the saved visual asset.'));
      }, 20000);
      function finish(err) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        if (err) { reject(err); return; }
        var asset = W.AutoCARPVisualAssets && W.AutoCARPVisualAssets[id];
        if (!asset) { reject(new Error('The saved visual asset did not register its data.')); return; }
        resolve(asset);
      }
      W.AutoCARPVisualAssets = W.AutoCARPVisualAssets || {};
      var prior = W.AutoCARPVisualAssets[id];
      if (prior) { finish(null); return; }
      var script = document.createElement('script');
      script.dataset.acVisualAsset = id;
      script.async = true;
      script.src = assetURL(id);
      script.onload = function () { finish(null); };
      script.onerror = function () { finish(new Error('Could not load the saved visual asset file.')); };
      (document.head || document.documentElement).appendChild(script);
    });
    return assetPromises[id];
  }

  function decodeFloat32(base64, expected, label) {
    if (base64 === '' && expected === 0) return new Float32Array(0);
    if (typeof base64 !== 'string' || !base64) throw new Error('Missing ' + label + ' binary data.');
    var binary;
    try { binary = W.atob(base64); } catch (e) { throw new Error('Invalid encoded ' + label + ' data.'); }
    var byteLength = binary.length;
    if (byteLength === 0 || byteLength % 4) throw new Error('Truncated ' + label + ' data.');
    var bytes = new Uint8Array(byteLength);
    for (var i = 0; i < byteLength; i++) bytes[i] = binary.charCodeAt(i);
    var view = new DataView(bytes.buffer);
    var out = new Float32Array(byteLength / 4);
    for (var j = 0; j < out.length; j++) out[j] = view.getFloat32(j * 4, true);
    if (expected !== undefined && out.length < expected) throw new Error('Incomplete ' + label + ' data.');
    return out;
  }

  function decodeUint32(base64, expected, label) {
    if (typeof base64 !== 'string' || !base64) throw new Error('Missing ' + label + ' data.');
    var binary;
    try { binary = W.atob(base64); } catch (e) { throw new Error('Invalid encoded ' + label + ' data.'); }
    if (binary.length === 0 || binary.length % 4) throw new Error('Truncated ' + label + ' data.');
    var bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    var view = new DataView(bytes.buffer);
    var out = new Uint32Array(binary.length / 4);
    for (var j = 0; j < out.length; j++) out[j] = view.getUint32(j * 4, true);
    if (expected !== undefined && out.length < expected) throw new Error('Incomplete ' + label + ' data.');
    return out;
  }

  function normalizeCase(c) {
    if (!c || typeof c !== 'object') return null;
    var id = safeText(c.id, '');
    if (!id) return null;
    return {
      id: id,
      taskId: safeText(c.taskId, ''),
      title: safeText(c.title, safeText(c.taskId, id)),
      arm: c.arm === 'native' ? 'native' : 'autocarp',
      trial: Number(c.trial) || 0,
      passed: c.passed === true,
      mode: MODES[c.mode] || safeText(c.mode, 'Saved run'),
      elapsedS: Number(c.elapsedS),
      reason: safeText(c.reason, ''),
      recordingNote: safeText(c.recordingNote, ''),
      assetId: safeText(c.assetId, ''),
      measurements: Array.isArray(c.measurements) ? c.measurements : [],
      checksUrl: safeText(c.checksUrl, ''),
      answerUrl: safeText(c.answerUrl, ''),
      evidenceUrl: safeText(c.evidenceUrl, ''),
      figureUrl: safeText(c.figureUrl, '')
    };
  }

  function initManifest() {
    manifest = W.AutoCARPRunManifest || manifest;
    if (!manifest || manifest.version !== 1 || !Array.isArray(manifest.cases)) {
      return false;
    }
    palette = Array.isArray(manifest.palette) ? manifest.palette.slice(0, 256) : [];
    if (palette.length !== 256) palette = [];
    cases = manifest.cases.map(normalizeCase).filter(Boolean);
    byId = Object.create(null);
    cases.forEach(function (c) { byId[c.id] = c; });
    return true;
  }

  function taskTitle(c) { return c.title || c.taskId || c.id; }

  function otherCase(c) {
    if (!c) return null;
    var sameTask = cases.filter(function (x) { return x.taskId === c.taskId; });
    var matched = sameTask.filter(function (x) {
      return x.trial === c.trial && x.arm !== c.arm && x.id !== c.id;
    });
    if (matched.length) return matched[0];
    var opposite = sameTask.filter(function (x) { return x.arm !== c.arm && x.id !== c.id; });
    if (opposite.length) {
      opposite.sort(function (a, b) { return Math.abs(a.trial - c.trial) - Math.abs(b.trial - c.trial); });
      return opposite[0];
    }
    var different = sameTask.filter(function (x) { return x.id !== c.id; });
    return different[0] || null;
  }

  function comparisonLabel(a, b) {
    if (!a || !b) return 'Single saved run';
    var matched = a.taskId === b.taskId && a.trial === b.trial && a.arm !== b.arm;
    if (matched) return 'Matched pair · same task and trial, opposite arms';
    if (a.taskId === b.taskId) return 'Illustrative comparison · different trials of one task';
    return 'Illustrative comparison · different tasks (not a controlled pair)';
  }

  function findSuccessFailure(c) {
    if (!c) return null;
    var same = cases.filter(function (x) { return x.taskId === c.taskId; });
    var pass = same.filter(function (x) { return x.passed; })[0];
    var fail = same.filter(function (x) { return !x.passed; })[0];
    if (!pass || !fail) return null;
    return [pass, fail];
  }

  function createDialog() {
    if (dialog) return dialog;
    dialog = el('dialog', 'ac-visual-dialog');
    dialog.id = 'ac-visual-inspector';
    dialog.setAttribute('aria-labelledby', 'ac-visual-dialog-title');
    dialog.setAttribute('aria-describedby', 'ac-visual-dialog-subtitle');
    dialog.addEventListener('cancel', function (event) {
      event.preventDefault();
      closeInspector();
    });
    dialog.addEventListener('close', function () { active = false; stopAll(); });

    var shell = el('div', 'ac-visual-shell');
    var header = el('header', 'ac-visual-header');
    var heading = el('div', 'ac-visual-heading');
    var eyebrow = el('p', 'ac-visual-eyebrow', 'Saved-run visual inspector');
    var title = el('h2', '', 'Inspect recorded outcomes');
    title.id = 'ac-visual-dialog-title';
    var subtitle = el('p', 'ac-visual-subtitle', 'Recorded outputs only · no simulation is running');
    subtitle.id = 'ac-visual-dialog-subtitle';
    heading.append(eyebrow, title, subtitle);
    var actions = el('div', 'ac-visual-header-actions');
    var linkCameras = el('label', 'ac-visual-check');
    var linkInput = el('input');
    linkInput.type = 'checkbox';
    linkInput.checked = true;
    linkInput.addEventListener('change', function () {
      linkedCamera = linkInput.checked;
      if (linkedCamera) renderLinked();
    });
    linkCameras.append(linkInput, document.createTextNode(' Link 3D views'));
    var playBoth = button('Play both', 'ac-visual-button ac-visual-accent', function () {
      playBothPanels();
    });
    playBothButton = playBoth;
    playBoth.disabled = true;
    var close = button('Close', 'ac-visual-button ac-visual-close', closeInspector);
    close.setAttribute('aria-label', 'Close visual inspector');
    actions.append(linkCameras, playBoth, close);
    header.append(heading, actions);

    var compareBar = el('div', 'ac-visual-comparebar');
    if (Array.isArray(manifest.downloads) && manifest.downloads.length) {
      var downloadWrap = el('span', 'ac-visual-downloads');
      manifest.downloads.forEach(function (download) {
        if (!download || !download.url) return;
        var a = el('a', 'ac-visual-link', safeText(download.label, 'Download saved data'));
        a.href = resolveURL(download.url, visualBase);
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        downloadWrap.appendChild(a);
      });
      if (downloadWrap.children.length) compareBar.appendChild(downloadWrap);
    }
    var compareButton = button('Compare success / failure', 'ac-visual-button', function () {
      var base = panels[0] && panels[0].caseData;
      if (!base) {
        compareStatus.textContent = 'Select a case before requesting a success/failure comparison.';
        compareStatus.dataset.tone = 'warning';
        return;
      }
      var pair = findSuccessFailure(base);
      if (!pair) {
        var hasFail = cases.some(function (x) { return x.taskId === base.taskId && !x.passed; });
        compareStatus.textContent = hasFail ? 'No recorded successful case for this task.' : 'No recorded failed case for this task.';
        compareStatus.dataset.tone = 'warning';
        return;
      }
      setPanelCase(0, pair[0]);
      setPanelCase(1, pair[1]);
      updateComparisonHeader();
      updateHash();
      compareStatus.textContent = 'Showing one recorded pass and one recorded failure. Results are not relabeled.';
      compareStatus.dataset.tone = 'info';
    });
    compareStatus = el('p', 'ac-visual-compare-status', 'Choose two runs to compare.');
    compareStatus.id = 'ac-visual-compare-status';
    compareStatus.setAttribute('role', 'status');
    compareBar.append(compareButton, compareStatus);
    if (!compareBar.querySelector('.ac-visual-downloads')) compareBar.classList.add('ac-visual-no-downloads');

    var pairHeader = el('div', 'ac-visual-pair-header');
    pairHeader.id = 'ac-visual-pair-header';
    pairHeader.textContent = 'Matched pair';
    var panelsRoot = el('div', 'ac-visual-panels');
    panelsRoot.id = 'ac-visual-panels';

    var footer = el('p', 'ac-visual-footer-note', 'Playback replays saved samples over about 6 seconds. Spatial frames are never interpolated; unavailable frames remain unavailable.');
    var provenance = el('a', 'ac-visual-link', ' Visualization provenance');
    provenance.href = resolveURL('provenance.json', visualBase);
    provenance.target = '_blank';
    provenance.rel = 'noopener noreferrer';
    footer.appendChild(provenance);
    shell.append(header, compareBar, pairHeader, panelsRoot, footer);
    dialog.appendChild(shell);
    document.body.appendChild(dialog);

    panels = [createPanel(0), createPanel(1)];
    panelsRoot.append(panels[0].root, panels[1].root);
    return dialog;
  }

  function createPanel(index) {
    var root = el('section', 'ac-visual-panel');
    root.setAttribute('aria-label', index === 0 ? 'Selected run' : 'Comparison run');
    var top = el('div', 'ac-visual-panel-top');
    var label = el('label', 'ac-visual-select-label', index === 0 ? 'Selected case' : 'Comparison case');
    var select = el('select', 'ac-visual-select');
    select.setAttribute('aria-label', index === 0 ? 'Selected case' : 'Comparison case');
    select.addEventListener('change', function () {
      var c = byId[select.value];
      if (c) setPanelCase(index, c, true);
    });
    label.appendChild(select);
    top.appendChild(label);

    var meta = el('div', 'ac-visual-meta');
    var badges = el('div', 'ac-visual-badges');
    var armBadge = el('span', 'ac-visual-badge');
    var resultBadge = el('span', 'ac-visual-badge');
    var modeBadge = el('span', 'ac-visual-badge');
    var trialText = el('span', 'ac-visual-trial');
    badges.append(armBadge, resultBadge, trialText, modeBadge);
    var elapsed = el('p', 'ac-visual-elapsed');
    meta.append(badges, elapsed);
    top.appendChild(meta);

    var canvasWrap = el('div', 'ac-visual-canvas-wrap');
    var canvas = el('canvas', 'ac-visual-canvas');
    canvas.tabIndex = 0;
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', 'Saved run visualization. Drag to rotate a 3D point cloud; use arrow keys to rotate and mouse wheel to zoom.');
    var empty = el('div', 'ac-visual-empty');
    empty.hidden = true;
    var missing = el('div', 'ac-visual-missing');
    missing.hidden = true;
    missing.setAttribute('role', 'status');
    var missingTitle = el('strong', '', 'NO RECORDED FRAME');
    var missingDetail = el('span', '');
    missing.append(missingTitle, missingDetail);
    var plotNote = el('p', 'ac-visual-plot-note');
    canvasWrap.append(canvas, empty, missing);

    var controls = el('div', 'ac-visual-controls');
    var play = button('Play', 'ac-visual-button ac-visual-play', function () { togglePlay(index); });
    play.disabled = true;
    play.setAttribute('aria-label', 'Play saved output');
    var slider = el('input', 'ac-visual-slider');
    slider.type = 'range';
    slider.min = '0';
    slider.max = '0';
    slider.step = '1';
    slider.value = '0';
    slider.disabled = true;
    slider.setAttribute('aria-label', 'Saved output position');
    var time = el('output', 'ac-visual-time', '—');
    time.setAttribute('aria-live', 'off');
    var speedLabel = el('label', 'ac-visual-speed', 'Speed ');
    var speed = el('select', 'ac-visual-speed-select');
    speed.setAttribute('aria-label', 'Playback speed');
    [['0.5', '0.5×'], ['1', '1×'], ['2', '2×']].forEach(function (pair) {
      var option = el('option', '', pair[1]);
      option.value = pair[0];
      if (pair[0] === '1') option.selected = true;
      speed.appendChild(option);
    });
    speedLabel.appendChild(speed);
    var reset = button('Reset view', 'ac-visual-button ac-visual-small', function () {
      if (linkedCamera) {
        camera = {yaw: -0.55, pitch: 0.38, zoom: 1};
        renderLinked();
      } else {
        panel.camera = {yaw: -0.55, pitch: 0.38, zoom: 1};
        renderPanel(panel);
      }
    });
    reset.disabled = true;
    controls.append(play, slider, time, speedLabel, reset);

    var legend = el('div', 'ac-visual-legend');
    legend.hidden = true;
    var legendTitle = el('span', 'ac-visual-legend-title', 'Membrane voltage');
    var legendBar = el('div', 'ac-visual-legend-bar');
    var legendLabels = el('div', 'ac-visual-legend-labels');
    legendLabels.append(el('span', '', '-90 mV'), el('span', '', '40 mV'));
    legend.append(legendTitle, legendBar, legendLabels);

    var info = el('div', 'ac-visual-info');
    var note = el('p', 'ac-visual-note');
    var reason = el('p', 'ac-visual-reason');
    info.append(note, reason);
    var tableWrap = el('div', 'ac-visual-table-wrap');
    var table = el('table', 'ac-visual-table');
    var caption = el('caption', '', 'Reported vs reference measurements');
    var thead = el('thead');
    var headRow = el('tr');
    ['Measurement', 'Reported', 'Reference', 'Match'].forEach(function (h) {
      headRow.appendChild(el('th', '', h));
    });
    thead.appendChild(headRow);
    var tbody = el('tbody');
    table.append(caption, thead, tbody);
    tableWrap.appendChild(table);
    var links = el('nav', 'ac-visual-links');
    links.setAttribute('aria-label', 'Run evidence links');
    info.append(tableWrap, links);

    root.append(top, canvasWrap, plotNote, controls, legend, info);

    var panel = {
      index: index,
      root: root,
      select: select,
      armBadge: armBadge,
      resultBadge: resultBadge,
      modeBadge: modeBadge,
      trialText: trialText,
      elapsed: elapsed,
      canvas: canvas,
      ctx: null,
      canvasWrap: canvasWrap,
      empty: empty,
      missing: missing,
      missingDetail: missingDetail,
      plotNote: plotNote,
      play: play,
      slider: slider,
      time: time,
      speed: speed,
      reset: reset,
      legend: legend,
      legendBar: legendBar,
      note: note,
      reason: reason,
      tbody: tbody,
      links: links,
      caseData: null,
      asset: null,
      assetKind: 'none',
      loading: false,
      loadToken: 0,
      decoded: null,
      frameIndex: 0,
      playing: false,
      raf: 0,
      playStart: 0,
      playOffset: 0,
      speedValue: 1,
      durationMs: 0,
      spatialTimes: [],
      availableTimes: [],
      frameCount: 0,
      camera: {yaw: -0.55, pitch: 0.38, zoom: 1},
      dragging: false,
      lastX: 0,
      lastY: 0,
      renderQueued: false,
      traceCursor: 0,
      curveReveal: 0,
      error: ''
    };
    try { panel.ctx = canvas.getContext('2d'); } catch (e) { panel.ctx = null; }
    bindCanvas(panel);
    if (W.ResizeObserver) {
      var resizeObserver = new W.ResizeObserver(function () {
        if (panel.caseData && panel.decoded) renderPanel(panel);
      });
      resizeObserver.observe(canvasWrap);
      panel.resizeObserver = resizeObserver;
    }
    slider.addEventListener('input', function () {
      var value = Number(slider.value) || 0;
      if (panel.assetKind === 'spatial') {
        panel.frameIndex = Math.max(0, Math.min(panel.spatialTimes.length - 1, value));
      } else if (panel.assetKind === 'trace') {
        panel.traceCursor = value / 1000;
      } else if (panel.assetKind === 'curve') {
        panel.curveReveal = value / 1000;
      }
      stopPlayback(panel);
      updatePanelReadout(panel);
      renderPanel(panel);
    });
    speed.addEventListener('change', function () {
      panel.speedValue = Number(speed.value) || 1;
      if (panel.playing) {
        panel.playStart = performance.now();
        panel.playOffset = currentPlaybackPosition(panel);
      }
    });
    return panel;
  }

  function populateSelectors(selected) {
    var groups = Object.create(null);
    cases.forEach(function (c) {
      var key = c.taskId + '\u0000' + taskTitle(c);
      if (!groups[key]) groups[key] = [];
      groups[key].push(c);
    });
    panels.forEach(function (panel, index) {
      var previous = panel.select.value;
      panel.select.textContent = '';
      Object.keys(groups).sort(function (a, b) {
        return taskTitle(groups[a][0]).localeCompare(taskTitle(groups[b][0]));
      }).forEach(function (key) {
        var group = el('optgroup');
        group.label = taskTitle(groups[key][0]);
        groups[key].sort(function (a, b) { return a.trial - b.trial || a.arm.localeCompare(b.arm); });
        groups[key].forEach(function (c) {
          var option = el('option', '', c.arm + ' · trial ' + c.trial + ' · ' + (c.passed ? 'passed' : 'failed'));
          option.value = c.id;
          group.appendChild(option);
        });
        panel.select.appendChild(group);
      });
      var pick = selected && selected[index] ? selected[index].id : (byId[previous] ? previous : (cases[0] && cases[0].id));
    if (selected && selected[index] && !byId[selected[index].id]) pick = cases[0] && cases[0].id;
      if (index === 1 && !selected && !byId[previous]) {
        var other = otherCase(cases[0]);
        if (other) pick = other.id;
      }
      if (pick && byId[pick]) panel.select.value = pick;
    });
  }

  function setPanelCase(index, c, userInitiated) {
    var panel = panels[index];
    if (!panel || !c) return;
    stopPlayback(panel);
    panel.loadToken += 1;
    var token = panel.loadToken;
    panel.caseData = c;
    panel.asset = null;
    panel.assetKind = 'none';
    panel.decoded = null;
    panel.frameIndex = 0;
    panel.traceCursor = 0;
    panel.curveReveal = 0;
    panel.error = '';
    panel.loading = true;
    panel.playing = false;
    panel.root.setAttribute('aria-busy', 'true');
    if (panel.select.value !== c.id) panel.select.value = c.id;
    panel.armBadge.textContent = c.arm === 'autocarp' ? 'AutoCARP' : 'Native agent';
    panel.armBadge.dataset.arm = c.arm;
    panel.resultBadge.textContent = c.passed ? 'Passed' : 'Failed';
    panel.resultBadge.dataset.pass = c.passed ? 'true' : 'false';
    panel.trialText.textContent = 'Trial ' + c.trial;
    panel.modeBadge.textContent = c.mode;
    panel.elapsed.textContent = 'Elapsed: ' + (Number.isFinite(c.elapsedS) ? c.elapsedS.toFixed(1) + ' s' : '—');
    panel.note.textContent = c.recordingNote ? 'Recording: ' + c.recordingNote : 'Recording note: none supplied.';
    panel.note.title = c.recordingNote || 'No recording note supplied.';
    panel.reason.textContent = c.reason ? 'Outcome reason: ' + c.reason : 'Outcome reason: none supplied.';
    panel.reason.title = c.reason || 'No outcome reason supplied.';
    panel.play.disabled = true;
    panel.slider.disabled = true;
    panel.slider.value = '0';
    panel.time.textContent = 'Loading saved output…';
    panel.empty.hidden = false;
    panel.empty.textContent = 'Loading saved output…';
    panel.missing.hidden = true;
    panel.legend.hidden = true;
    panel.reset.disabled = true;
    renderLinks(panel);
    renderMeasurements(panel);
    updateComparisonHeader();
    if (userInitiated) updateHash();

    var entry = manifest.assets && manifest.assets[c.assetId];
    var kind = (entry && entry.kind) || 'none';
    panel.assetKind = kind;
    if (!c.assetId || !entry) {
      showPanelMessage(panel, 'No saved visual output is registered for this run. Evidence links remain available below.');
      panel.loading = false;
      panel.root.setAttribute('aria-busy', 'false');
      return;
    }
    if (kind === 'none') {
      loadAsset(c.assetId).then(function (asset) {
        if (token !== panel.loadToken) return;
        panel.asset = asset || {kind: 'none'};
        panel.loading = false;
        panel.root.setAttribute('aria-busy', 'false');
        showPanelMessage(panel, (asset && asset.message) || 'No saved visual output for this run.');
        renderNoneDiagnostics(panel);
      }).catch(function (err) {
        if (token !== panel.loadToken) return;
        panel.loading = false;
        panel.root.setAttribute('aria-busy', 'false');
        showPanelMessage(panel, err.message, true);
      });
      return;
    }

    loadAsset(c.assetId).then(function (asset) {
      if (token !== panel.loadToken) return;
      try {
        validateAsset(asset, kind);
        var finalize = function () {
          if (token !== panel.loadToken) return;
          try {
            panel.asset = asset;
            panel.assetKind = asset.kind;
            panel.decoded = prepareAsset(panel, asset);
            panel.loading = false;
            panel.root.setAttribute('aria-busy', 'false');
            panel.empty.hidden = true;
            panel.reset.disabled = !(asset.kind === 'spatial' || asset.kind === 'geometry');
            panel.play.disabled = !(asset.kind === 'spatial' || asset.kind === 'trace' || asset.kind === 'curve');
            setupPlayback(panel);
            updatePanelReadout(panel);
            renderPanel(panel);
          } catch (err3) {
            panel.loading = false;
            panel.root.setAttribute('aria-busy', 'false');
            showPanelMessage(panel, 'The saved visual data is malformed: ' + err3.message, true);
          }
        };
        if (asset.kind === 'spatial' && asset.geometryId) {
          loadAsset(asset.geometryId).then(function (geometryAsset) {
            if (token !== panel.loadToken) return;
            try {
              validateAsset(geometryAsset, 'geometry');
              finalize();
            } catch (err4) {
              panel.loading = false;
              panel.root.setAttribute('aria-busy', 'false');
              showPanelMessage(panel, 'The saved spatial geometry is malformed: ' + err4.message, true);
            }
          }).catch(function () {
            if (token !== panel.loadToken) return;
            panel.loading = false;
            panel.root.setAttribute('aria-busy', 'false');
            showPanelMessage(panel, 'The spatial geometry needed by this recording could not be loaded.', true);
          });
        } else {
          finalize();
        }
      } catch (err2) {
        panel.loading = false;
        panel.root.setAttribute('aria-busy', 'false');
        showPanelMessage(panel, 'The saved visual data is malformed: ' + err2.message, true);
      }
    }).catch(function (err) {
      if (token !== panel.loadToken) return;
      panel.loading = false;
      panel.root.setAttribute('aria-busy', 'false');
      showPanelMessage(panel, err.message, true);
    });
  }

  function validateAsset(asset, expectedKind) {
    if (!asset || typeof asset !== 'object') throw new Error('empty asset payload');
    if (asset.kind !== expectedKind) throw new Error('asset kind does not match its manifest entry');
    if (asset.kind === 'geometry') {
      if (!Number.isFinite(Number(asset.count)) || Number(asset.count) <= 0) throw new Error('geometry has no points');
      if (typeof asset.xyz64 !== 'string') throw new Error('geometry coordinates are missing');
    } else if (asset.kind === 'spatial') {
      if (!Number.isFinite(Number(asset.count)) || Number(asset.count) <= 0) throw new Error('spatial data has no samples');
      if (!Array.isArray(asset.timesMs) || !asset.timesMs.length) throw new Error('declared spatial times are missing');
      if (typeof asset.values64 !== 'string') throw new Error('spatial values are missing');
    } else if (asset.kind === 'trace') {
      if (!Number.isFinite(Number(asset.count)) || Number(asset.count) <= 1) throw new Error('trace has too few samples');
      if (typeof asset.t64 !== 'string' || typeof asset.y64 !== 'string') throw new Error('trace samples are missing');
    } else if (asset.kind === 'curve') {
      if (!Array.isArray(asset.x) || !Array.isArray(asset.y) || !asset.x.length || asset.x.length !== asset.y.length) throw new Error('curve arrays are missing or unequal');
    } else if (asset.kind !== 'none') {
      throw new Error('unsupported asset kind');
    }
  }

  function prepareAsset(panel, asset) {
    if (asset.kind === 'geometry') {
      var count = Number(asset.count);
      var xyz = decodeFloat32(asset.xyz64, count * 3, 'geometry coordinates');
      var ids = asset.sampleNodeIds64 ? decodeUint32(asset.sampleNodeIds64, 0, 'sample node ids') : new Uint32Array(0);
      var details = [];
      if (Number.isFinite(Number(asset.sourceNodeCount))) details.push(formatNumber(Number(asset.sourceNodeCount)) + ' source nodes');
      if (Number.isFinite(Number(asset.surfaceNodeCount))) details.push(formatNumber(Number(asset.surfaceNodeCount)) + ' boundary nodes');
      if (asset.selection) details.push(String(asset.selection));
      details.push('neutral geometry · no voltage or time claim');
      if (Array.isArray(asset.extentMm) && asset.extentMm.length === 3) details.push('extent ' + asset.extentMm.map(function (v) { return formatNumber(Number(v)); }).join(' × ') + ' mm');
      panel.plotNote.textContent = details.join(' · ');
      return {xyz: xyz, ids: ids, pointCount: count};
    }
    if (asset.kind === 'spatial') {
      var n = Number(asset.count);
      var declared = asset.timesMs.map(Number);
      var available = Array.isArray(asset.availableTimesMs) ? asset.availableTimesMs.map(Number).filter(Number.isFinite) : [];
      var framesAvailable = Number.isFinite(Number(asset.framesAvailable)) ? Number(asset.framesAvailable) : Math.floor(decodeFloat32(asset.values64, 0, 'spatial values').length / n);
      framesAvailable = Math.max(0, Math.min(declared.length, Math.floor(framesAvailable)));
      var values = decodeFloat32(asset.values64, framesAvailable * n, 'spatial values');
      var geometryId = asset.geometryId;
      if (!geometryId || !manifest.assets || !manifest.assets[geometryId]) throw new Error('spatial data has no geometry reference');
      var g = W.AutoCARPVisualAssets && W.AutoCARPVisualAssets[geometryId];
      if (!g) throw new Error('spatial geometry has not been loaded');
      if (g.kind !== 'geometry') throw new Error('spatial geometry reference has the wrong kind');
      var geom = prepareAsset(panel, g);
      if (!geom || geom.pointCount !== n) throw new Error('spatial geometry is unavailable or has a different sample count');
      if (framesAvailable < 0 || framesAvailable > declared.length) throw new Error('invalid recorded frame count');
      if (available.length < framesAvailable) available = declared.slice(0, framesAvailable);
      if (asset.completeFile === false && asset.missingReason) panel.plotNote.textContent = 'Partial recording: ' + asset.missingReason;
      else panel.plotNote.textContent = String(g.selection || 'Saved mesh nodes') + ' · saved spatial output';
      panel.plotNote.textContent += ' · ' + framesAvailable + ' of ' + declared.length + ' declared frames saved';
      return {xyz: geom.xyz, ids: geom.ids, pointCount: n, values: values, declared: declared, available: available, framesAvailable: framesAvailable, missingReason: asset.missingReason || ''};
    }
    if (asset.kind === 'trace') {
      var tc = Math.floor(Number(asset.count));
      var t = decodeFloat32(asset.t64, tc, 'trace times');
      var y = decodeFloat32(asset.y64, tc, 'trace values');
      var replay = null;
      if (asset.replayY64) replay = decodeFloat32(asset.replayY64, tc, 'replay trace values');
      var traceStart = Number(asset.startMs);
      var traceEnd = Number(asset.endMs);
      if (!Number.isFinite(traceStart)) traceStart = t[0];
      if (!Number.isFinite(traceEnd)) traceEnd = t[tc - 1];
      if (!(traceEnd > traceStart)) throw new Error('trace time span is invalid');
      panel.plotNote.textContent = asset.displayNote || 'Actual recorded samples, thinned for display; metrics were computed before thinning.';
      return {t: t, y: y, replay: replay, quantity: asset.quantity || 'Vm', units: asset.units || '', startMs: traceStart, endMs: traceEnd, apd: asset.apd || null};
    }
    if (asset.kind === 'curve') {
      var cx = asset.x.map(Number), cy = asset.y.map(Number);
      if (cx.some(function (v) { return !Number.isFinite(v); }) || cy.some(function (v) { return !Number.isFinite(v); })) throw new Error('curve contains non-finite values');
      panel.plotNote.textContent = asset.displayNote || 'Parameter/iteration curve · not a temporal simulation.';
      return {x: cx, y: cy, xLabel: asset.xLabel || 'Parameter', yLabel: asset.yLabel || 'Value', label: asset.label || 'Saved curve', targetY: asset.targetY};
    }
    return null;
  }

  function setupPlayback(panel) {
    var kind = panel.assetKind;
    panel.playOffset = 0;
    panel.frameIndex = 0;
    panel.traceCursor = 0;
    panel.curveReveal = 0;
    if (kind === 'spatial') {
      var times = panel.decoded.declared;
      panel.spatialTimes = times;
      panel.frameCount = times.length;
      panel.durationMs = Math.max(0, Number(times[times.length - 1]) - Number(times[0]));
      panel.durationMs = panel.durationMs || 1;
      panel.slider.min = '0';
      panel.slider.max = String(Math.max(0, times.length - 1));
      panel.slider.step = '1';
      panel.slider.value = '0';
      panel.slider.disabled = times.length <= 1;
      panel.play.disabled = times.length <= 1;
      panel.time.textContent = formatTime(times[0]) + ' · frame 1/' + times.length;
    } else if (kind === 'trace') {
      panel.durationMs = Math.max(0, Number(panel.decoded.endMs) - Number(panel.decoded.startMs));
      panel.slider.min = '0';
      panel.slider.max = '1000';
      panel.slider.step = '1';
      panel.slider.value = '0';
      panel.slider.disabled = false;
      panel.play.disabled = false;
      panel.time.textContent = formatTime(panel.decoded.startMs);
    } else if (kind === 'curve') {
      panel.durationMs = 1;
      panel.slider.min = '0';
      panel.slider.max = '1000';
      panel.slider.step = '1';
      panel.slider.value = '0';
      panel.slider.disabled = false;
      panel.play.disabled = false;
      panel.time.textContent = 'Saved parameter curve';
    } else {
      panel.slider.disabled = true;
      panel.play.disabled = true;
      panel.time.textContent = 'Static saved output';
    }
    panel.play.textContent = 'Play';
    panel.play.setAttribute('aria-label', 'Play saved output');
    updatePlayBoth();
  }

  function showPanelMessage(panel, message, isError) {
    panel.empty.hidden = false;
    panel.empty.textContent = message;
    panel.empty.dataset.error = isError ? 'true' : 'false';
    panel.missing.hidden = true;
    panel.legend.hidden = true;
    panel.play.disabled = true;
    panel.slider.disabled = true;
    panel.reset.disabled = true;
    panel.time.textContent = 'No playable saved output';
    panel.assetKind = 'none';
    panel.decoded = null;
    panel.ctx && panel.ctx.clearRect(0, 0, panel.canvas.width, panel.canvas.height);
    updatePlayBoth();
  }

  function renderNoneDiagnostics(panel) {
    var asset = panel.asset;
    if (!asset || !asset.diagnostics || typeof asset.diagnostics !== 'object') return;
    var entries = Object.keys(asset.diagnostics);
    if (!entries.length) return;
    var details = el('details', 'ac-visual-diagnostics');
    details.appendChild(el('summary', '', 'Saved diagnostics'));
    var pre = el('pre', '', JSON.stringify(asset.diagnostics, null, 2));
    details.appendChild(pre);
    panel.empty.appendChild(document.createElement('br'));
    panel.empty.appendChild(details);
  }

  function renderMeasurements(panel) {
    var c = panel.caseData;
    panel.tbody.textContent = '';
    var measurements = c && Array.isArray(c.measurements) ? c.measurements : [];
    if (!measurements.length) {
      var tr = el('tr');
      var td = el('td', 'ac-visual-muted', 'No measurement comparison was supplied for this run.');
      td.colSpan = 4;
      tr.appendChild(td);
      panel.tbody.appendChild(tr);
      return;
    }
    measurements.forEach(function (m) {
      if (!m || typeof m !== 'object') return;
      var row = el('tr');
      row.appendChild(el('td', '', safeText(m.label, safeText(m.key, 'Measurement'))));
      row.appendChild(el('td', '', displayValue(m.reported)));
      row.appendChild(el('td', '', displayValue(m.expected)));
      var match = el('td', 'ac-visual-match');
      if (m.matched === true) {
        match.textContent = '✓ Match';
        match.dataset.match = 'true';
      } else if (m.matched === false) {
        match.textContent = '✕ Different';
        match.dataset.match = 'false';
      } else {
        match.textContent = 'Not assessed';
        match.dataset.match = 'unknown';
      }
      row.appendChild(match);
      panel.tbody.appendChild(row);
    });
  }

  function renderLinks(panel) {
    var c = panel.caseData;
    panel.links.textContent = '';
    if (!c) return;
    var items = [
      ['Frozen checks', c.checksUrl],
      ['Agent answer', c.answerUrl],
      ['Raw evidence', c.evidenceUrl]
    ];
    if (c.figureUrl) items.push(['Agent-authored figure', c.figureUrl]);
    items.forEach(function (item) {
      if (!item[1]) return;
      var a = el('a', 'ac-visual-link', item[0]);
      a.href = evidenceURL(item[1]);
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      panel.links.appendChild(a);
    });
    if (!panel.links.children.length) panel.links.appendChild(el('span', 'ac-visual-muted', 'No evidence links were supplied.'));
  }

  function currentPlaybackPosition(panel) {
    if (!panel.playing) return panel.playOffset || 0;
    var elapsed = (performance.now() - panel.playStart) * panel.speedValue;
    var cycle = 6000;
    var hold = 800;
    var total = cycle + hold;
    var pos = (panel.playOffset + elapsed) % total;
    return Math.min(pos, cycle);
  }

  function togglePlay(index) {
    var panel = panels[index];
    if (!panel || panel.play.disabled) return;
    if (panel.playing) {
      stopPlayback(panel);
      return;
    }
    startPlayback(panel);
  }

  function startPlayback(panel, synchronized) {
    if (!panel || panel.play.disabled) return;
    var kind = panel.assetKind;
    if (kind !== 'spatial' && kind !== 'trace' && kind !== 'curve') return;
    panel.playing = true;
    panel.playStart = performance.now();
    if (panel.playOffset >= 6000) panel.playOffset = 0;
    panel.play.textContent = 'Pause';
    panel.play.setAttribute('aria-label', 'Pause saved output');
    var tick = function () {
      if (!panel.playing) return;
      var pos = currentPlaybackPosition(panel);
      applyPlaybackPosition(panel, pos);
      if (pos >= 6000) {
        panel.playOffset = 6000;
        panel.playing = false;
        panel.play.textContent = 'Replay';
        panel.play.setAttribute('aria-label', 'Replay saved output');
        updatePlayBoth();
        return;
      }
      panel.raf = requestAnimationFrame(tick);
    };
    panel.raf = requestAnimationFrame(tick);
    updatePlayBoth();
  }

  function stopPlayback(panel) {
    if (!panel) return;
    if (panel.playing) {
      panel.playOffset = currentPlaybackPosition(panel);
    }
    panel.playing = false;
    if (panel.raf) cancelAnimationFrame(panel.raf);
    panel.raf = 0;
    if (panel.play) {
      panel.play.textContent = panel.playOffset >= 6000 ? 'Replay' : 'Play';
      panel.play.setAttribute('aria-label', panel.playOffset >= 6000 ? 'Replay saved output' : 'Play saved output');
    }
    updatePlayBoth();
  }

  function stopAll() {
    panels.forEach(function (p) { stopPlayback(p); });
  }

  function applyPlaybackPosition(panel, pos) {
    var fraction = Math.max(0, Math.min(1, pos / 6000));
    if (panel.assetKind === 'spatial') {
      var count = panel.spatialTimes.length;
      if (count) {
        var index = fraction >= 1 ? count - 1 : Math.min(count - 1, Math.floor(fraction * count));
        if (index !== panel.frameIndex) {
          panel.frameIndex = index;
          panel.slider.value = String(index);
          updatePanelReadout(panel);
          renderPanel(panel);
        }
      }
    } else if (panel.assetKind === 'trace') {
      panel.traceCursor = fraction;
      if (panel.slider.value !== String(Math.round(fraction * 1000))) panel.slider.value = String(Math.round(fraction * 1000));
      updatePanelReadout(panel);
      renderPanel(panel);
    } else if (panel.assetKind === 'curve') {
      panel.curveReveal = fraction;
      panel.slider.value = String(Math.round(fraction * 1000));
      updatePanelReadout(panel);
      renderPanel(panel);
    }
  }

  function playBothPanels() {
    var playable = panels.filter(function (p) { return p.caseData && !p.play.disabled && (p.assetKind === 'spatial' || p.assetKind === 'trace' || p.assetKind === 'curve'); });
    if (!playable.length) return;
    var anyPlaying = playable.some(function (p) { return p.playing; });
    if (anyPlaying) {
      playable.forEach(function (p) { stopPlayback(p); });
      playBothButton.textContent = 'Play both';
      return;
    }
    playable.forEach(function (p) {
      p.playOffset = 0;
      p.frameIndex = 0;
      p.traceCursor = 0;
      p.curveReveal = 0;
      startPlayback(p, true);
    });
    playBothButton.textContent = 'Pause both';
  }

  function updatePlayBoth() {
    if (!playBothButton) return;
    var playable = panels.filter(function (p) { return p.caseData && !p.play.disabled && (p.assetKind === 'spatial' || p.assetKind === 'trace' || p.assetKind === 'curve'); });
    playBothButton.disabled = !playable.length;
    playBothButton.textContent = playable.some(function (p) { return p.playing; }) ? 'Pause both' : 'Play both';
    var domains = playable.map(function (p) { return p.assetKind; }).filter(function (v, i, a) { return a.indexOf(v) === i; });
    if (playable.length > 1 && domains.length > 1) {
      playBothButton.title = 'Starts independent playback clocks for each saved output type.';
      playBothButton.textContent += ' (independent clocks)';
    } else {
      playBothButton.title = 'Starts both saved outputs together on independent playback clocks.';
    }
  }

  function updatePanelReadout(panel) {
    if (!panel || !panel.decoded) return;
    if (panel.assetKind === 'spatial') {
      var times = panel.spatialTimes;
      if (!times.length) return;
      var i = Math.max(0, Math.min(times.length - 1, panel.frameIndex));
      var declared = times[i];
      var available = panel.decoded.framesAvailable;
      var isMissing = i >= available;
      var lastTime = null;
      if (available > 0 && panel.decoded.available.length) lastTime = panel.decoded.available[Math.min(available - 1, panel.decoded.available.length - 1)];
      else if (available > 0 && times.length) lastTime = times[Math.min(available - 1, times.length - 1)];
      panel.missing.hidden = !isMissing;
      if (isMissing) {
        panel.missingDetail.textContent = ' at ' + formatTime(declared) + (lastTime !== null && lastTime !== undefined ? ' · last saved frame ' + formatTime(lastTime) : ' · no complete saved frame');
        panel.legend.hidden = true;
      } else {
        panel.legend.hidden = false;
      }
      var framePart = ' · frame ' + (i + 1) + '/' + times.length + ' · ' + available + '/' + times.length + ' recorded';
      panel.time.textContent = formatTime(declared) + framePart + (isMissing ? ' · NO RECORDED FRAME' : '');
      panel.slider.value = String(i);
    } else if (panel.assetKind === 'trace') {
      var d = panel.decoded;
      var start = Number.isFinite(d.startMs) ? d.startMs : d.t[0];
      var end = Number.isFinite(d.endMs) ? d.endMs : d.t[d.t.length - 1];
      var t = start + (end - start) * panel.traceCursor;
      panel.time.textContent = formatTime(t) + ' · recorded span ' + formatTime(start) + '–' + formatTime(end);
      panel.slider.value = String(Math.round(panel.traceCursor * 1000));
    } else if (panel.assetKind === 'curve') {
      panel.time.textContent = 'Parameter/iteration position ' + Math.round(panel.curveReveal * 100) + '% · not elapsed time';
      panel.slider.value = String(Math.round(panel.curveReveal * 1000));
    }
  }

  function updateComparisonHeader() {
    var header = document.getElementById('ac-visual-pair-header');
    if (!header) return;
    var a = panels[0] && panels[0].caseData;
    var b = panels[1] && panels[1].caseData;
    header.textContent = comparisonLabel(a, b);
    var title = document.getElementById('ac-visual-dialog-title');
    if (title && a) title.textContent = taskTitle(a);
    var types = panels.filter(function (p) { return p.caseData; }).map(function (p) { return p.assetKind; }).filter(function (v, i, arr) { return arr.indexOf(v) === i; });
    if (panels[0] && panels[0].caseData && panels[1] && panels[1].caseData && types.length > 1) {
      header.textContent += ' · Independent clocks and axes';
    }
  }

  function renderLinked() {
    panels.forEach(function (p) { if (p.caseData) renderPanel(p); });
  }

  function canvasSize(panel) {
    var rect = panel.canvas.getBoundingClientRect ? panel.canvas.getBoundingClientRect() : {width: 640, height: 360};
    var cssWidth = Math.max(280, Math.floor(rect.width || panel.canvas.clientWidth || 640));
    var cssHeight = Math.max(250, Math.floor(rect.height || panel.canvas.clientHeight || 360));
    var ratio = Math.min(2, W.devicePixelRatio || 1);
    var width = Math.round(cssWidth * ratio);
    var height = Math.round(cssHeight * ratio);
    if (panel.canvas.width !== width || panel.canvas.height !== height) {
      panel.canvas.width = width;
      panel.canvas.height = height;
    }
    var ctx = panel.ctx;
    if (ctx && ctx.setTransform) ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    return {width: cssWidth, height: cssHeight, ratio: ratio};
  }

  function renderPanel(panel) {
    if (!panel || !panel.ctx) return;
    drawPanel(panel);
  }

  function drawPanel(panel) {
    var size = canvasSize(panel);
    var ctx = panel.ctx;
    if (!ctx) return;
    var w = size.width;
    var h = size.height;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = '#f7faf8';
    ctx.fillRect(0, 0, w, h);
    if (!panel.decoded || !panel.asset) return;
    if (panel.assetKind === 'spatial') drawSpatial(panel, ctx, w, h, false);
    else if (panel.assetKind === 'geometry') drawSpatial(panel, ctx, w, h, true);
    else if (panel.assetKind === 'trace') drawTrace(panel, ctx, w, h);
    else if (panel.assetKind === 'curve') drawCurve(panel, ctx, w, h);
  }

  function projectPoints(panel, xyz, count, w, h, cameraState) {
    var minX = Infinity, minY = Infinity, minZ = Infinity;
    var maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    for (var i = 0; i < count; i++) {
      var x = xyz[i * 3], y = xyz[i * 3 + 1], z = xyz[i * 3 + 2];
      if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) continue;
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
      if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
    }
    if (!Number.isFinite(minX)) return null;
    var cx = (minX + maxX) / 2, cy = (minY + maxY) / 2, cz = (minZ + maxZ) / 2;
    var extent = Math.max(maxX - minX, maxY - minY, maxZ - minZ, 1e-6);
    var scale = Math.min(w, h) * 0.72 * cameraState.zoom / extent;
    var cyaw = Math.cos(cameraState.yaw), syaw = Math.sin(cameraState.yaw);
    var cp = Math.cos(cameraState.pitch), sp = Math.sin(cameraState.pitch);
    var points = new Float32Array(count * 4);
    var depthMin = Infinity, depthMax = -Infinity;
    for (var j = 0; j < count; j++) {
      var px = (xyz[j * 3] - cx) * scale;
      // Anatomical z is vertical; y is depth in the initial view.
      var py = (xyz[j * 3 + 2] - cz) * scale;
      var pz = -(xyz[j * 3 + 1] - cy) * scale;
      var x1 = cyaw * px - syaw * pz;
      var z1 = syaw * px + cyaw * pz;
      var y1 = cp * py - sp * z1;
      var z2 = sp * py + cp * z1;
      points[j * 4] = w / 2 + x1;
      points[j * 4 + 1] = h / 2 - y1;
      points[j * 4 + 2] = z2;
      points[j * 4 + 3] = j;
      if (z2 < depthMin) depthMin = z2;
      if (z2 > depthMax) depthMax = z2;
    }
    var order = new Uint32Array(count);
    for (var k = 0; k < count; k++) order[k] = k;
    var depths = new Float32Array(count);
    for (var m = 0; m < count; m++) depths[m] = points[m * 4 + 2];
    order.sort(function (a, b) { return depths[a] - depths[b]; });
    return {points: points, order: order, depthMin: depthMin, depthMax: depthMax, extent: extent};
  }

  function drawSpatial(panel, ctx, w, h, geometryOnly) {
    var d = panel.decoded;
    var cam = linkedCamera ? camera : panel.camera;
    var projected = projectPoints(panel, d.xyz, d.pointCount, w, h, cam);
    if (!projected) {
      showPanelMessage(panel, 'The saved spatial geometry contains no finite coordinates.', true);
      return;
    }
    var missingFrame = false;
    var values = null;
    if (!geometryOnly) {
      var index = Math.max(0, Math.min(panel.spatialTimes.length - 1, panel.frameIndex));
      missingFrame = index >= d.framesAvailable;
      if (!missingFrame) values = d.values.subarray(index * d.pointCount, (index + 1) * d.pointCount);
    }
    var paletteReady = palette.length === 256;
    var baseRadius = Math.max(0.65, Math.min(2.1, Math.min(w, h) / 280));
    var depthSpan = Math.max(1e-6, projected.depthMax - projected.depthMin);
    for (var oi = 0; oi < projected.order.length; oi++) {
      var i = projected.order[oi];
      var x = projected.points[i * 4];
      var y = projected.points[i * 4 + 1];
      var depth = projected.points[i * 4 + 2];
      var shade = 0.72 + 0.28 * ((depth - projected.depthMin) / depthSpan);
      var radius = baseRadius * (0.82 + 0.3 * ((depth - projected.depthMin) / depthSpan));
      if (geometryOnly || missingFrame) {
        var gray = Math.round(142 + 45 * ((depth - projected.depthMin) / depthSpan));
        ctx.fillStyle = 'rgb(' + gray + ',' + gray + ',' + gray + ')';
      } else if (paletteReady) {
        var v = values[i];
        var norm = Math.max(0, Math.min(1, (v - (-90)) / 130));
        var ci = Math.max(0, Math.min(255, Math.round(norm * 255)));
        ctx.fillStyle = Number.isFinite(v) ? palette[ci] : '#a0a8ad';
        ctx.globalAlpha = shade;
      }
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 1;
    }
    if (!geometryOnly && !missingFrame && paletteReady) {
      drawLegend(panel);
    } else if (geometryOnly) {
      panel.legend.hidden = true;
    }
  }

  function drawLegend(panel) {
    if (panel.legend.hidden || !panel.legendBar) return;
    var bar = panel.legendBar;
    bar.textContent = '';
    if (palette.length === 256) {
      var gradient = 'linear-gradient(90deg,' + palette.filter(function (_, i) { return i % 16 === 0; }).concat([palette[255]]).join(',') + ')';
      bar.style.background = gradient;
    } else {
      bar.style.background = 'linear-gradient(90deg,#0d0887,#cc4778,#f0f921)';
    }
  }

  function drawTrace(panel, ctx, w, h) {
    var d = panel.decoded;
    var pad = {left: 68, right: 18, top: 22, bottom: 46};
    var pw = Math.max(10, w - pad.left - pad.right);
    var ph = Math.max(10, h - pad.top - pad.bottom);
    var n = Math.min(d.t.length, d.y.length);
    if (n < 2) return;
    var tMin = Number.isFinite(d.startMs) ? d.startMs : d.t[0];
    var tMax = Number.isFinite(d.endMs) ? d.endMs : d.t[n - 1];
    var yMin = Infinity, yMax = -Infinity;
    for (var i = 0; i < n; i++) {
      var yv = d.y[i];
      if (!Number.isFinite(yv)) continue;
      if (yv < yMin) yMin = yv;
      if (yv > yMax) yMax = yv;
      if (d.replay && Number.isFinite(d.replay[i])) {
        if (d.replay[i] < yMin) yMin = d.replay[i];
        if (d.replay[i] > yMax) yMax = d.replay[i];
      }
    }
    if (!Number.isFinite(yMin) || !Number.isFinite(yMax)) return;
    if (yMin === yMax) { yMin -= 1; yMax += 1; }
    var yPad = (yMax - yMin) * 0.08;
    yMin -= yPad; yMax += yPad;
    function xMap(t) { return pad.left + (t - tMin) / Math.max(1e-9, tMax - tMin) * pw; }
    function yMap(v) { return pad.top + (yMax - v) / (yMax - yMin) * ph; }
    drawAxes(ctx, pad, pw, ph, tMin, tMax, yMin, yMax, 'Time (ms)', (d.quantity || 'Vm') + (d.units ? ' (' + d.units + ')' : ''));
    if (d.apd && d.quantity === 'Vm' && Number.isFinite(Number(d.apd.startMs)) && Number.isFinite(Number(d.apd.endMs))) {
      var ax0 = xMap(Number(d.apd.startMs));
      var ax1 = xMap(Number(d.apd.endMs));
      ctx.fillStyle = 'rgba(20,184,166,.12)';
      ctx.fillRect(Math.min(ax0, ax1), pad.top, Math.abs(ax1 - ax0), ph);
      ctx.strokeStyle = '#0f766e';
      ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(ax0, pad.top); ctx.lineTo(ax0, pad.top + ph); ctx.moveTo(ax1, pad.top); ctx.lineTo(ax1, pad.top + ph); ctx.stroke();
      ctx.fillStyle = '#0f766e';
      ctx.font = '11px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('APD ' + formatNumber(d.apd.valueMs) + ' ms', (ax0 + ax1) / 2, pad.top + 28);
    }
    ctx.strokeStyle = 'rgba(52,73,85,.25)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (var j = 0; j < n; j++) {
      var x = xMap(d.t[j]);
      var yy = yMap(d.y[j]);
      if (j === 0) ctx.moveTo(x, yy); else ctx.lineTo(x, yy);
    }
    ctx.stroke();
    if (d.replay) {
      ctx.strokeStyle = 'rgba(244,114,94,.28)';
      ctx.beginPath();
      for (var r = 0; r < n; r++) {
        var rx = xMap(d.t[r]);
        var ry = yMap(d.replay[r]);
        if (r === 0) ctx.moveTo(rx, ry); else ctx.lineTo(rx, ry);
      }
      ctx.stroke();
    }
    var cursorT = tMin + (tMax - tMin) * panel.traceCursor;
    var cutoff = xMap(cursorT);
    ctx.save();
    ctx.beginPath(); ctx.rect(pad.left, pad.top, Math.max(0, cutoff - pad.left), ph); ctx.clip();
    ctx.strokeStyle = '#0f766e';
    ctx.lineWidth = 2;
    ctx.beginPath();
    for (var k = 0; k < n; k++) {
      var xx = xMap(d.t[k]);
      var yyy = yMap(d.y[k]);
      if (k === 0) ctx.moveTo(xx, yyy); else ctx.lineTo(xx, yyy);
    }
    ctx.stroke();
    if (d.replay) {
      ctx.strokeStyle = '#e76f51';
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      for (var rr = 0; rr < n; rr++) {
        var xxx = xMap(d.t[rr]);
        var yyyy = yMap(d.replay[rr]);
        if (rr === 0) ctx.moveTo(xxx, yyyy); else ctx.lineTo(xxx, yyyy);
      }
      ctx.stroke();
    }
    ctx.restore();
    ctx.strokeStyle = '#163b4d';
    ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.moveTo(cutoff, pad.top); ctx.lineTo(cutoff, pad.top + ph); ctx.stroke();
    ctx.fillStyle = '#163b4d';
    ctx.font = '11px system-ui, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText(formatTime(cursorT), Math.min(cutoff + 5, w - 70), pad.top + 12);
    if (d.replay) {
      ctx.fillStyle = '#0f766e';
      ctx.fillText('Recorded', pad.left + 4, pad.top + 13);
      ctx.fillStyle = '#e76f51';
      ctx.fillText('Replay', pad.left + 74, pad.top + 13);
    }
  }

  function drawCurve(panel, ctx, w, h) {
    var d = panel.decoded;
    var pad = {left: 64, right: 20, top: 26, bottom: 50};
    var pw = Math.max(10, w - pad.left - pad.right);
    var ph = Math.max(10, h - pad.top - pad.bottom);
    var n = Math.min(d.x.length, d.y.length);
    if (n < 1) return;
    var xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
    for (var i = 0; i < n; i++) {
      if (!Number.isFinite(d.x[i]) || !Number.isFinite(d.y[i])) continue;
      if (d.x[i] < xMin) xMin = d.x[i]; if (d.x[i] > xMax) xMax = d.x[i];
      if (d.y[i] < yMin) yMin = d.y[i]; if (d.y[i] > yMax) yMax = d.y[i];
    }
    if (d.targetY !== undefined && d.targetY !== null && Number.isFinite(Number(d.targetY))) {
      yMin = Math.min(yMin, Number(d.targetY)); yMax = Math.max(yMax, Number(d.targetY));
    }
    if (!Number.isFinite(xMin) || !Number.isFinite(yMin)) return;
    if (xMin === xMax) { xMin -= 1; xMax += 1; }
    if (yMin === yMax) { yMin -= 1; yMax += 1; }
    var xPad = (xMax - xMin) * 0.04, yPad = (yMax - yMin) * 0.1;
    xMin -= xPad; xMax += xPad; yMin -= yPad; yMax += yPad;
    function xm(x) { return pad.left + (x - xMin) / (xMax - xMin) * pw; }
    function ym(y) { return pad.top + (yMax - y) / (yMax - yMin) * ph; }
    drawAxes(ctx, pad, pw, ph, xMin, xMax, yMin, yMax, d.xLabel, d.yLabel);
    if (d.targetY !== undefined && d.targetY !== null && Number.isFinite(Number(d.targetY))) {
      var ty = ym(Number(d.targetY));
      ctx.save();
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = '#e76f51';
      ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(pad.left, ty); ctx.lineTo(pad.left + pw, ty); ctx.stroke();
      ctx.restore();
      ctx.fillStyle = '#b4432d';
      ctx.font = '11px system-ui, sans-serif';
      ctx.textAlign = 'right';
      ctx.fillText('target ' + formatNumber(Number(d.targetY)), pad.left + pw - 3, ty - 5);
    }
    var revealCount = Math.max(1, Math.ceil(n * Math.max(0.001, panel.curveReveal)));
    ctx.strokeStyle = 'rgba(20,80,100,.18)';
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    for (var j = 0; j < n; j++) {
      var x = xm(d.x[j]), y = ym(d.y[j]);
      if (j === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.stroke();
    ctx.strokeStyle = '#0f766e';
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    for (var k = 0; k < revealCount; k++) {
      var xx = xm(d.x[k]), yy = ym(d.y[k]);
      if (k === 0) ctx.moveTo(xx, yy); else ctx.lineTo(xx, yy);
    }
    ctx.stroke();
    ctx.fillStyle = '#0f766e';
    for (var p = 0; p < revealCount; p++) {
      ctx.beginPath(); ctx.arc(xm(d.x[p]), ym(d.y[p]), 3, 0, Math.PI * 2); ctx.fill();
    }
    ctx.fillStyle = '#163b4d';
    ctx.font = '12px system-ui, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText(d.label, pad.left + 4, pad.top + 13);
    ctx.fillStyle = '#60717a';
    ctx.font = '11px system-ui, sans-serif';
    ctx.fillText('Saved parameter/iteration curve · not time evolution', pad.left + 4, pad.top + 29);
  }

  function drawAxes(ctx, pad, pw, ph, xMin, xMax, yMin, yMax, xLabel, yLabel) {
    ctx.strokeStyle = '#9aabb2';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(pad.left, pad.top); ctx.lineTo(pad.left, pad.top + ph); ctx.lineTo(pad.left + pw, pad.top + ph);
    ctx.stroke();
    ctx.fillStyle = '#536770';
    ctx.font = '11px system-ui, sans-serif';
    ctx.textAlign = 'center';
    for (var i = 0; i <= 4; i++) {
      var xv = xMin + (xMax - xMin) * i / 4;
      var x = pad.left + pw * i / 4;
      ctx.fillText(formatNumber(Number(xv.toFixed(2))), x, pad.top + ph + 17);
      ctx.strokeStyle = 'rgba(120,140,148,.13)';
      ctx.beginPath(); ctx.moveTo(x, pad.top); ctx.lineTo(x, pad.top + ph); ctx.stroke();
    }
    ctx.textAlign = 'right';
    for (var j = 0; j <= 4; j++) {
      var yv = yMax - (yMax - yMin) * j / 4;
      var y = pad.top + ph * j / 4;
      ctx.fillStyle = '#536770';
      ctx.fillText(formatNumber(Number(yv.toFixed(2))), pad.left - 6, y + 4);
      ctx.strokeStyle = 'rgba(120,140,148,.13)';
      ctx.beginPath(); ctx.moveTo(pad.left, y); ctx.lineTo(pad.left + pw, y); ctx.stroke();
    }
    ctx.fillStyle = '#334e5a';
    ctx.font = '12px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(xLabel || '', pad.left + pw / 2, pad.top + ph + 36);
    ctx.save();
    ctx.translate(15, pad.top + ph / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillText(yLabel || '', 0, 0);
    ctx.restore();
  }

  function bindCanvas(panel) {
    var canvas = panel.canvas;
    canvas.addEventListener('pointerdown', function (event) {
      if (panel.assetKind !== 'spatial' && panel.assetKind !== 'geometry') return;
      panel.dragging = true;
      panel.lastX = event.clientX;
      panel.lastY = event.clientY;
      if (canvas.setPointerCapture) { try { canvas.setPointerCapture(event.pointerId); } catch (e) {} }
      event.preventDefault();
    });
    canvas.addEventListener('pointermove', function (event) {
      if (!panel.dragging) return;
      var dx = event.clientX - panel.lastX;
      var dy = event.clientY - panel.lastY;
      panel.lastX = event.clientX;
      panel.lastY = event.clientY;
      rotatePanel(panel, dx * 0.008, dy * 0.008);
    });
    function endDrag(event) {
      if (!panel.dragging) return;
      panel.dragging = false;
      if (canvas.releasePointerCapture) { try { canvas.releasePointerCapture(event.pointerId); } catch (e) {} }
    }
    canvas.addEventListener('pointerup', endDrag);
    canvas.addEventListener('pointercancel', endDrag);
    canvas.addEventListener('pointerleave', endDrag);
    canvas.addEventListener('wheel', function (event) {
      if (panel.assetKind !== 'spatial' && panel.assetKind !== 'geometry') return;
      event.preventDefault();
      var target = linkedCamera ? camera : panel.camera;
      var factor = Math.exp(-event.deltaY * 0.001);
      target.zoom = Math.max(0.45, Math.min(4, target.zoom * factor));
      if (linkedCamera) renderLinked(); else renderPanel(panel);
    }, {passive: false});
    canvas.addEventListener('keydown', function (event) {
      if (panel.assetKind !== 'spatial' && panel.assetKind !== 'geometry') return;
      var step = event.shiftKey ? 0.22 : 0.1;
      var handled = true;
      if (event.key === 'ArrowLeft') rotatePanel(panel, -step, 0);
      else if (event.key === 'ArrowRight') rotatePanel(panel, step, 0);
      else if (event.key === 'ArrowUp') rotatePanel(panel, 0, -step);
      else if (event.key === 'ArrowDown') rotatePanel(panel, 0, step);
      else if (event.key === '+' || event.key === '=') {
        var t = linkedCamera ? camera : panel.camera;
        t.zoom = Math.min(4, t.zoom * 1.15);
        if (linkedCamera) renderLinked(); else renderPanel(panel);
      } else if (event.key === '-') {
        var t2 = linkedCamera ? camera : panel.camera;
        t2.zoom = Math.max(0.45, t2.zoom / 1.15);
        if (linkedCamera) renderLinked(); else renderPanel(panel);
      } else if (event.key === 'Home') {
        if (linkedCamera) camera = {yaw: -0.55, pitch: 0.38, zoom: 1};
        else panel.camera = {yaw: -0.55, pitch: 0.38, zoom: 1};
        if (linkedCamera) renderLinked(); else renderPanel(panel);
      } else handled = false;
      if (handled) event.preventDefault();
    });
  }

  function rotatePanel(panel, yawDelta, pitchDelta) {
    var target = linkedCamera ? camera : panel.camera;
    target.yaw += yawDelta;
    target.pitch = Math.max(-1.45, Math.min(1.45, target.pitch + pitchDelta));
    if (linkedCamera) renderLinked(); else renderPanel(panel);
  }

  function pathToCaseId(path) {
    if (!path) return '';
    path = String(path).replace(/\\/g, '/');
    try { path = decodeURIComponent(path); } catch (e) {}
    path = path.replace(/^\/+/, '').replace(/\/verification\.json(?:[?#].*)?$/, '').replace(/\/+$/, '');
    if (byId[path]) return path;
    var matches = cases.filter(function (c) {
      return c.id === path || c.id.endsWith('/' + path) || path.endsWith('/' + c.id) || (c.checksUrl && path.endsWith(c.checksUrl.replace(/\/verification\.json$/, '')));
    });
    return matches.length ? matches[0].id : '';
  }

  function findCaseForDetails(details) {
    var explicit = details.getAttribute('data-case-path') || details.dataset.casePath;
    var id = pathToCaseId(explicit || '');
    if (id) return byId[id];
    if (explicit && byId[String(explicit).replace(/^\/+|\/+$/g, '')]) return byId[String(explicit).replace(/^\/+|\/+$/g, '')];
    var links = details.querySelectorAll('a[href]');
    for (var i = 0; i < links.length; i++) {
      var href = links[i].getAttribute('href') || '';
      if (/\/verification\.json(?:[?#].*)?$/.test(href) || /verification\.json/.test(href)) {
        id = pathToCaseId(href);
        if (id) return byId[id];
      }
    }
    return null;
  }

  function findCaseForLink(link) {
    var href = link.getAttribute('href') || '';
    var id = pathToCaseId(href);
    if (id) return byId[id];
    var container = link.closest ? link.closest('details') : null;
    return container ? findCaseForDetails(container) : null;
  }

  function targetIsCoarse() {
    return W.matchMedia && W.matchMedia('(pointer: coarse)').matches;
  }

  function openInspector(primary, secondary, trigger) {
    if (!initManifest()) {
      showGlobalMessage('The saved-run manifest is unavailable or malformed. Open the report through its published index page.');
      return;
    }
    createDialog();
    stopAll();
    var first = primary && byId[primary.id] ? byId[primary.id] : (byId[primary] || cases[0]);
    if (!first) {
      showGlobalMessage('No cases are available in the saved-run manifest.');
      return;
    }
    var second = secondary && byId[secondary.id] ? byId[secondary.id] : (byId[secondary] || otherCase(first));
    if (second && first && second.id === first.id) second = otherCase(first);
    populateSelectors([first, second]);
    if (first) setPanelCase(0, first);
    if (second) setPanelCase(1, second);
    else {
      panels[1].caseData = null;
      panels[1].select.value = '';
      showPanelMessage(panels[1], 'No comparison case selected. Choose any saved run from the selector above.');
    }
    updateComparisonHeader();
    if (!dialog.open) {
      lastFocus = trigger || document.activeElement;
      if (typeof dialog.showModal === 'function') dialog.showModal();
      else dialog.setAttribute('open', '');
    }
    active = true;
    updateHash();
    if (document.body) document.body.style.overflow = 'hidden';
    var title = document.getElementById('ac-visual-dialog-title');
    if (title) title.textContent = first ? taskTitle(first) : 'Saved-run inspector';
    var close = dialog.querySelector('.ac-visual-close');
    if (close) close.focus();
    if (first && !reducedMotion && !targetIsCoarse()) {
      setTimeout(function () {
        if (!active || !dialog.open) return;
        panels.forEach(function (p) { if (p.caseData && !p.play.disabled) startPlayback(p); });
      }, 350);
    }
  }

  function closeInspector() {
    if (!dialog) return;
    stopAll();
    if (typeof dialog.close === 'function' && dialog.open) dialog.close();
    else dialog.removeAttribute('open');
    active = false;
    if (document.body) document.body.style.overflow = '';
    if (lastFocus && typeof lastFocus.focus === 'function') {
      try { lastFocus.focus(); } catch (e) {}
    }
    if (parseHash()) {
      openedFromHash = false;
      try {
        history.replaceState(null, '', location.pathname + location.search);
      } catch (e) {}
    }
  }

  function showGlobalMessage(message) {
    var region = document.getElementById('ac-visual-global-status');
    if (!region) {
      region = el('p', 'ac-visual-global-status', message);
      region.id = 'ac-visual-global-status';
      region.setAttribute('role', 'alert');
      var target = document.querySelector('main') || document.body;
      target.insertBefore(region, target.firstChild);
    }
    region.textContent = message;
  }

  function updateHash() {
    if (!dialog || !dialog.open) return;
    var a = panels[0] && panels[0].caseData;
    var b = panels[1] && panels[1].caseData;
    if (!a) return;
    var hash = '#run=' + encodeURIComponent(a.id) + (b ? '&compare=' + encodeURIComponent(b.id) : '');
    try { history.replaceState(null, '', location.pathname + location.search + hash); } catch (e) { location.hash = hash; }
  }

  function parseHash() {
    var raw = String(location.hash || '').replace(/^#/, '');
    if (!raw) return null;
    var params = new URLSearchParams(raw);
    var run = params.get('run');
    if (!run) return null;
    var compare = params.get('compare');
    return {run: run, compare: compare || ''};
  }

  function openFromHash() {
    var target = parseHash();
    if (!target || !initManifest()) return;
    var primary = byId[target.run];
    if (!primary) {
      showGlobalMessage('The run named in this link is not present in the saved manifest.');
      return;
    }
    var secondary = target.compare ? byId[target.compare] : null;
    if (target.compare && !secondary) showGlobalMessage('The comparison run named in this link is not present; a default comparison is shown instead.');
    openedFromHash = true;
    openInspector(primary, secondary || otherCase(primary), document.activeElement);
  }

  function enhanceReport() {
    if (!initManifest()) return;
    var detailsList = document.querySelectorAll('details[data-host][data-scale][data-pass]');
    Array.prototype.forEach.call(detailsList, function (details) {
      var summary = details.querySelector('summary');
      if (!summary || summary.dataset.acVisualEnhanced) return;
      var c = findCaseForDetails(details);
      if (!c) return;
      summary.dataset.acVisualEnhanced = 'true';
      summary.classList.add('ac-visual-run-summary');
      summary.setAttribute('role', 'button');
      summary.setAttribute('tabindex', '0');
      summary.setAttribute('aria-haspopup', 'dialog');
      summary.setAttribute('aria-label', summary.textContent.trim() + '. Open visual inspector.');
      summary.addEventListener('click', function (event) {
        if (event.target && event.target.closest && event.target.closest('a,button')) return;
        event.preventDefault();
        openInspector(c, otherCase(c), summary);
      });
      summary.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' || event.key === ' ') {
          if (event.target !== summary) return;
          event.preventDefault();
          openInspector(c, otherCase(c), summary);
        }
      });
      var rawLink = null;
      var links = details.querySelectorAll('a[href]');
      for (var i = 0; i < links.length; i++) {
        if (/\/verification\.json(?:[?#].*)?$/.test(links[i].getAttribute('href') || '')) { rawLink = links[i]; break; }
      }
      var toggle = button('Raw details', 'ac-visual-button ac-visual-raw-toggle', function (event) {
        event.stopPropagation();
        details.open = !details.open;
        toggle.setAttribute('aria-expanded', details.open ? 'true' : 'false');
      });
      toggle.setAttribute('aria-expanded', details.open ? 'true' : 'false');
      summary.appendChild(document.createTextNode(' '));
      summary.appendChild(toggle);
      details.addEventListener('toggle', function () {
        toggle.setAttribute('aria-expanded', details.open ? 'true' : 'false');
      });
    });

    var controls = Array.prototype.slice.call(document.querySelectorAll('a[href*="controls/"][href$="verification.json"], a[href*="controls/"][href*="verification.json?"]'));
    controls.forEach(function (link) {
      if (link.dataset.acVisualized) return;
      var c = findCaseForLink(link);
      if (!c) return;
      link.dataset.acVisualized = 'true';
      var visualize = button('Visualize outcome', 'ac-visual-button ac-visual-small ac-visual-control-button', function (event) {
        event.preventDefault();
        event.stopPropagation();
        openInspector(c, otherCase(c), visualize);
      });
      link.insertAdjacentElement('afterend', visualize);
      if (link.parentNode) link.parentNode.insertBefore(document.createTextNode(' '), link.nextSibling);
    });
  }

  function addExploreToolbar() {
    if (!initManifest()) return;
    if (document.getElementById('ac-visual-explore')) return;
    var firstImage = document.querySelector("main img, article img");
    if (!firstImage) return;
    var toolbar = el('section', 'ac-visual-explore');
    toolbar.id = 'ac-visual-explore';
    toolbar.setAttribute('aria-labelledby', 'ac-visual-explore-title');
    var title = el('h2', '', 'Explore saved simulations');
    title.id = 'ac-visual-explore-title';
    var intro = el('p', 'ac-visual-explore-intro', 'Click any run below to compare its recorded outputs. All 78 attempts and 3 controls are included, with frozen checks and source links.');
    var buttons = el('div', 'ac-visual-explore-buttons');
    var demos = [
      {
        label: 'Organ success vs failure',
        description: 'The same prepared-ventricle task: a complete paced run beside a timed-out attempt.',
        run: 'pi/organ-execute/trial-2/autocarp',
        compare: 'pi/organ-execute/trial-3/autocarp'
      },
      {
        label: 'Cell pass vs analysis failure',
        description: 'A passed pacing run beside a failed run of the same task; compare traces and measurements.',
        run: 'pi/cell-execute/trial-2/autocarp',
        compare: 'pi/cell-execute/trial-1/autocarp'
      },
      {
        label: '3D tissue pair',
        description: 'A 3D numerical benchmark beside its matched native-arm attempt.',
        run: 'pi/tissue-slab/trial-3/autocarp',
        compare: 'pi/tissue-slab/trial-3/native'
      }
    ];
    demos.forEach(function (demo) {
      var wrap = el('div', 'ac-visual-explore-item');
      var b = button(demo.label, 'ac-visual-button ac-visual-explore-button', function () {
        if (!byId[demo.run]) {
          showGlobalMessage('The requested demo case is not present in this saved manifest.');
          return;
        }
        openInspector(byId[demo.run], byId[demo.compare] || otherCase(byId[demo.run]), b);
      });
      var desc = el('p', '', demo.description);
      wrap.append(b, desc);
      buttons.appendChild(wrap);
    });
    toolbar.append(title, intro, buttons);
    firstImage.parentNode.insertBefore(toolbar, firstImage);
  }

  function boot() {
    if (!initManifest()) {
      showGlobalMessage('Saved-run visual data is not available. The report and its evidence links still work.');
      return;
    }
    enhanceReport();
    // CA-18 uses its own case list; omit the legacy CA-12 demo toolbar.
    W.addEventListener('hashchange', function () { openFromHash(); });
    if (parseHash()) openFromHash();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  W.AutoCARPInspector = {
    open: function (runId, compareId) {
      var a = byId[runId] || cases[0];
      openInspector(a, byId[compareId] || otherCase(a), document.activeElement);
    },
    close: closeInspector,
    manifest: function () { return manifest; }
  };
}());
