'use strict';
const $ = (id) => document.getElementById(id);
const unknown = {
  state: 'unknown',
  title: 'Conditions unknown',
  summary: 'Waiting for fresh, valid readings.',
  actions: ['Check the USB connection and make sure the local service is running.'],
  metrics: [
    { key: 'co2', label: 'Carbon dioxide', unit: 'ppm' },
    { key: 'temperature', label: 'Temperature', unit: '°C' },
    { key: 'humidity', label: 'Relative humidity', unit: '%' },
  ].map((m) => ({ ...m, value: null, state: 'unknown' })),
};
const ranges = { co2: 'Target ≤ 1,000 ppm', temperature: 'Target 20–26 °C', humidity: 'Target 30–60 %' };
const labels = { good: 'In range', low: 'Too low', high: 'Too high', unknown: 'No reading' };
let token = '',
  snapshot = null,
  receivedAt = 0,
  metric = 'co2',
  busy = false,
  noticeTimer,
  connectionError = '';
const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function notify(message) {
  $('notice').textContent = message;
  $('notice').hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => ($('notice').hidden = true), 6000);
}
async function api(path, body) {
  const headers = {};
  if (token) headers.Authorization = 'Bearer ' + token;
  const options = { headers, cache: 'no-store', signal: AbortSignal.timeout(5000) };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    options.method = 'POST';
    options.body = JSON.stringify(body);
  }
  const response = await fetch('/api/' + path, options);
  if (!response.ok) {
    if (response.status === 401 && headers.Authorization === (token ? 'Bearer ' + token : undefined)) {
      IndoorPairing.clear();
      token = '';
      $('session-list').replaceChildren();
      $('access-form').hidden = false;
    }
    let message = 'The local service is unavailable.';
    try {
      message = (await response.json()).error || message;
    } catch {}
    throw new Error(message);
  }
  return response;
}
function render() {
  const age =
    snapshot?.age_seconds == null ? Infinity : snapshot.age_seconds + (Date.now() - receivedAt) / 1000;
  const fresh = snapshot?.fresh && age <= 7 && Date.now() - receivedAt < 7000;
  const a = fresh ? snapshot.assessment : unknown;
  const needsPairing = !snapshot && !$('access-form').hidden;
  $('hero').className = 'condition-hero ' + a.state;
  $('overall-state').textContent = { good: 'Good', bad: 'Needs attention', unknown: 'Unknown' }[a.state];
  $('overall-symbol').textContent = { good: '✓', bad: '!', unknown: '—' }[a.state];
  // Only replace live-region text when the assessment changes.
  if ($('overall-title').textContent !== a.title) $('overall-title').textContent = a.title;
  if ($('overall-summary').textContent !== a.summary) $('overall-summary').textContent = a.summary;
  $('updated').textContent = fresh
    ? 'Updated ' + Math.floor(age) + 's ago'
    : snapshot?.timestamp
      ? 'Waiting for a fresh reading'
      : 'No reading yet';
  $('connection').textContent = !snapshot
    ? $('access-form').hidden
      ? 'Service offline'
      : 'Pairing required'
    : fresh
      ? '● Live sensor'
      : snapshot.connected
        ? 'Waiting for sensor'
        : 'Sensor disconnected';
  const detail = $('connection-detail');
  detail.hidden = !!fresh;
  detail.textContent = connectionError || snapshot?.message || 'Connecting to the monitor…';
  $('metrics').replaceChildren(
    ...a.metrics.map((m) => {
      const card = el('article', 'metric-card ' + m.state),
        top = el('div', 'metric-top', m.label);
      const value = el(
        'div',
        'metric-value ' + m.state,
        m.value == null ? '—' : m.key === 'co2' ? number.format(m.value) : m.value.toFixed(1),
      );
      value.append(el('span', 'metric-unit', m.unit));
      card.append(
        top,
        value,
        miniGraph(m.key),
        el(
          'div',
          'metric-status ' + m.state,
          (m.state === 'good' ? '✓ ' : m.state === 'unknown' ? '— ' : '! ') + labels[m.state],
        ),
        el('p', 'metric-range', ranges[m.key]),
      );
      return card;
    }),
  );
  const actions = needsPairing
    ? ['Scan the QR code from Connect mobile device on your laptop.']
    : a.actions;
  $('actions').replaceChildren(...actions.map((action) => el('li', '', action)));
  const session = snapshot?.session;
  $('record-form').hidden = !!session;
  $('stop-recording').hidden = !session;
  $('recording-description').textContent = session
    ? 'Recording ' +
      session.room +
      ' · ' +
      session.kind +
      ' · started ' +
      new Date(session.started_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : 'Save a session to compare your room over time.';
  $('record-button').disabled = !snapshot || busy;
  $('stop-recording').disabled = !snapshot || busy;
  drawChart();
}
function svg(tag, attrs, text) {
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text !== undefined) e.textContent = text;
  return e;
}
function miniGraph(key) {
  const graph = svg('svg', { viewBox: '0 0 240 58', class: 'mini-graph', role: 'img' });
  const history = (snapshot?.history || []).slice(-48);
  const readings = history.map((row) => row[key]).filter(Number.isFinite);
  graph.setAttribute(
    'aria-label',
    readings.length
      ? 'Recent readings, from ' + Math.min(...readings) + ' to ' + Math.max(...readings)
      : 'Waiting for readings',
  );
  if (!readings.length) return graph;
  const low = Math.min(...readings),
    high = Math.max(...readings);
  const spread = Math.max(high - low, key === 'co2' ? 30 : 0.5);
  const y = (value) => 31 - ((value - (high + low) / 2) * 43) / spread;
  let segment = [],
    previousTime = 0;
  function finishSegment() {
    if (!segment.length) return;
    const coords = segment.map((point) => point.join(',')).join(' ');
    graph.append(
      svg('polygon', {
        points: segment[0][0] + ',56 ' + coords + ' ' + segment.at(-1)[0] + ',56',
        class: 'area',
      }),
    );
    graph.append(svg('polyline', { points: coords, class: 'trace' }));
    const [cx, cy] = segment.at(-1);
    graph.append(svg('circle', { cx, cy, r: 2.6, class: 'sample' }));
    segment = [];
  }
  history.forEach((row, index) => {
    const time = Date.parse(row.timestamp);
    if (!Number.isFinite(row[key]) || time - previousTime > 7500) finishSegment();
    previousTime = time;
    if (!Number.isFinite(row[key])) return;
    const x = 4 + (48 - history.length + index) * 4.9;
    if (key === 'co2')
      graph.append(
        svg('rect', { x, y: y(row[key]), width: 3, height: 56 - y(row[key]), rx: 1, class: 'sample' }),
      );
    else segment.push([x, y(row[key])]);
  });
  finishSegment();
  return graph;
}
function drawChart() {
  const end = Date.now();
  const start = end - Number($('time-range').value) * 60000;
  const rows = (snapshot?.history || [])
    .map((row) => ({
      ...row,
      time: Date.parse(row.timestamp),
    }))
    .filter((row) => row.time >= start && row.time <= end);
  const firstLabel = new Date(start).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const measurement = unknown.metrics.find((item) => item.key === metric);
  $('chart-empty').hidden = plot($('chart'), rows, measurement, start, end, firstLabel, 'Now');
}

function plot(chart, rows, measurement, start, end, firstLabel, lastLabel) {
  const { key, label, unit } = measurement;
  chart.replaceChildren();
  let low = Infinity,
    high = -Infinity,
    count = 0;
  for (const row of rows) {
    if (!Number.isFinite(row[key])) continue;
    low = Math.min(low, row[key]);
    high = Math.max(high, row[key]);
    count++;
  }
  const digits = key === 'co2' ? 0 : 1;
  const description = count
    ? count + ' readings from ' + low.toFixed(digits) + ' to ' + high.toFixed(digits) + ' ' + unit
    : 'No valid readings';
  chart.setAttribute('aria-label', label + ' · ' + description);
  chart.append(svg('title', {}, label + ' · ' + description));
  if (!count) return false;
  const pad = Math.max((high - low) * 0.18, key === 'co2' ? 10 : 0.2);
  const min = low - pad,
    max = high + pad;
  const x = (time) => 64 + ((time - start) / Math.max(1, end - start)) * 522;
  const y = (value) => 154 - ((value - min) / (max - min)) * 136;
  for (let i = 0; i <= 2; i++) {
    const v = min + (i * (max - min)) / 2;
    chart.append(
      svg('line', { x1: 64, x2: 586, y1: y(v), y2: y(v), class: 'grid' }),
      svg('text', { x: 54, y: y(v) + 5, 'text-anchor': 'end' }, v.toFixed(digits)),
    );
  }
  chart.append(
    svg('text', { x: 64, y: 190 }, firstLabel),
    svg('text', { x: 586, y: 190, 'text-anchor': 'end' }, lastLabel),
  );
  let path = '',
    previous = null;
  function markLast() {
    if (previous)
      chart.append(svg('circle', { cx: x(previous.time), cy: y(previous[key]), r: 3, class: 'point' }));
  }
  for (const row of rows) {
    if (
      previous &&
      (!Number.isFinite(row[key]) || row.time - previous.time > 7500 || row.time < previous.time)
    ) {
      markLast();
      previous = null;
    }
    if (!Number.isFinite(row[key])) continue;
    path += (previous ? ' L' : ' M') + x(row.time).toFixed(2) + ',' + y(row[key]).toFixed(2);
    previous = row;
  }
  chart.append(svg('path', { d: path, class: 'trend' }));
  markLast();
  return true;
}
async function poll() {
  try {
    snapshot = await (await api('status')).json();
    $('access-form').hidden = true;
    if (snapshot.source !== 'sensor') throw new Error('Start the USB sensor service.');
    receivedAt = Date.now();
    connectionError = '';
  } catch (error) {
    snapshot = null;
    connectionError = error.message;
  }
  render();
}
function duration(seconds) {
  const total = Math.max(0, Math.round(seconds));
  const minutes = Math.floor(total / 60);
  return minutes + ':' + String(total % 60).padStart(2, '0');
}

async function showGraphs(container, path) {
  container.replaceChildren(el('p', 'muted', 'Loading graphs…'));
  try {
    const rows = await (await api(path + '/readings')).json();
    if (!rows.some((row) => row.co2 != null)) {
      container.replaceChildren(el('p', 'muted', 'This session has no valid readings yet.'));
      return;
    }
    const end = rows.reduce((latest, row) => Math.max(latest, row.time), 0);
    const figures = unknown.metrics.map((measurement) => {
      const figure = el('figure', 'recording-plot');
      const chart = svg('svg', { viewBox: '0 0 600 205', role: 'img' });
      plot(chart, rows, measurement, 0, end, '0:00', duration(end / 1000));
      figure.append(el('figcaption', '', measurement.label + ' · ' + measurement.unit), chart);
      return figure;
    });
    container.replaceChildren(
      ...figures,
      el('p', 'caption', 'Elapsed time (min:sec) · Gaps indicate missing readings.'),
    );
  } catch (error) {
    container.replaceChildren(el('p', 'muted', error.message));
  }
}

function recordingRow(session) {
  const path = 'sessions/' + encodeURIComponent(session.id);
  const row = el('article', 'session-row');
  const header = el('div', 'session-header');
  const info = el('div');
  const state = session.completed ? duration(session.duration_s) : 'In progress or incomplete';
  info.append(
    el('h2', '', session.room),
    el('p', '', new Date(session.started_at).toLocaleString() + ' · ' + session.kind + ' · ' + state),
  );
  const actions = el('div', 'session-actions');
  const charts = el('div', 'recording-charts');
  charts.id = 'graphs-' + session.id;
  charts.hidden = true;
  const view = el('button', 'view-graphs', 'View graphs');
  view.setAttribute('aria-controls', charts.id);
  view.setAttribute('aria-expanded', 'false');
  view.onclick = () => {
    charts.hidden = !charts.hidden;
    view.setAttribute('aria-expanded', String(!charts.hidden));
    view.textContent = charts.hidden ? 'View graphs' : 'Hide graphs';
    if (!charts.hidden) showGraphs(charts, path);
  };
  const download = el('button', 'secondary', 'Download CSV');
  download.onclick = async () => {
    download.disabled = true;
    try {
      const response = await api(path + '/csv');
      const url = URL.createObjectURL(await response.blob());
      const link = el('a');
      link.href = url;
      link.download = session.id + '.csv';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      notify(error.message);
    } finally {
      download.disabled = false;
    }
  };
  actions.append(view, download);
  header.append(info, actions);
  row.append(header, charts);
  return row;
}

async function loadRecordings() {
  const list = $('session-list');
  list.replaceChildren(el('p', 'muted', 'Loading recordings…'));
  try {
    const sessions = await (await api('sessions')).json();
    if (!sessions.length) {
      list.replaceChildren(el('div', 'empty-state', 'No recordings yet. Start one from Overview.'));
      return;
    }
    list.replaceChildren(...sessions.map(recordingRow));
  } catch (error) {
    list.replaceChildren(el('p', 'muted', error.message));
  }
}
document.querySelectorAll('[data-page]').forEach(
  (button) =>
    (button.onclick = () => {
      document
        .querySelectorAll('.page')
        .forEach((page) => (page.hidden = page.id !== button.dataset.page));
      document.querySelectorAll('[data-page]').forEach((b) => {
        b.classList.toggle('selected', b === button);
        if (b === button) b.setAttribute('aria-current', 'page');
        else b.removeAttribute('aria-current');
      });
      if (button.dataset.page === 'history') loadRecordings();
      window.scrollTo({ top: 0 });
    }),
);
document.querySelectorAll('[data-metric]').forEach(
  (button) =>
    (button.onclick = () => {
      metric = button.dataset.metric;
      document
        .querySelectorAll('[data-metric]')
        .forEach((b) => b.setAttribute('aria-pressed', String(b === button)));
      drawChart();
    }),
);
$('time-range').onchange = drawChart;
$('refresh-history').onclick = loadRecordings;
$('access-form').onsubmit = async (e) => {
  e.preventDefault();
  IndoorPairing.clear();
  token = $('token').value.trim();
  $('token').value = '';
  await poll();
  if (snapshot && !$('history').hidden) loadRecordings();
  notify(
    snapshot ? 'Connected to the bridge.' : 'Connection failed. Check the token and local service.',
  );
};
async function recording(path, body) {
  busy = true;
  render();
  try {
    await api(path, body);
    await poll();
    notify(path.endsWith('start') ? 'Recording started.' : 'Recording saved. Find it in Recordings.');
  } catch (e) {
    notify(e.message);
  } finally {
    busy = false;
    render();
  }
}
$('record-form').onsubmit = (e) => {
  e.preventDefault();
  recording('sessions/start', { room: $('room').value, kind: $('kind').value });
};
$('stop-recording').onclick = () => recording('sessions/finish', {});
$('today').textContent = new Date().toLocaleDateString(undefined, {
  weekday: 'long',
  month: 'short',
  day: 'numeric',
});
render();
IndoorPairing.mount();
(async function start() {
  try {
    token = await IndoorPairing.initialize();
  } catch (error) {
    notify(error.message);
  }
  (async function loop() {
    await poll();
    setTimeout(loop, 2000);
  })();
  setInterval(render, 1000);
})();
