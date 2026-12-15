/* 141회 도시계획기술사 암기 — 오프라인 PWA (프레임워크 없음) */
'use strict';

const STORE_KEY = 'pe141.v1';
const EXAM = '2027-01-30';
const REST_UNTIL = '2027-01-18'; // 6주 2회전 시작일: 1·3·7일 복습을 모두 통과한 블록은 이날까지 쉼
const INTERVALS = [1, 2, 4];     // 학습일 기준 1·3·7일 = 단계별 간격 1→2→4일
const PASS = 0.8;                // 소제목·핵심어 각각 80% 이상이면 「맞음」
const EXAM_MIN = { 논술: 25, 용어: 10 }; // 교시당 100분: 논술 4문 → 문항당 25분, 단답(용어) 10문 → 문항당 10분
const WEEK_RANGES = [
  ['2026-12-14', '2026-12-20'], ['2026-12-21', '2026-12-27'], ['2026-12-28', '2027-01-03'],
  ['2027-01-04', '2027-01-10'], ['2027-01-11', '2027-01-17'], ['2027-01-18', '2027-01-24'], ['2027-01-25', '2027-01-30']];
const WEEK_NOTE = ['★★★ 13블록', '★★★ 7블록 + 복습', '★★★ 12블록', '★★★ 16블록', '★★ 51블록 목차 + N26', '★★★ 2회전 · ★★ 목차 2회', '틀린 블록 · 1단계 5블록'];

/* ---------- 날짜 ---------- */
const pad = n => String(n).padStart(2, '0');
const QS = new URLSearchParams(location.search);
function todayStr() {
  const q = QS.get('today');
  if (q && /^\d{4}-\d{2}-\d{2}$/.test(q)) return q;
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
function toDate(s) { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); }
function addDays(s, n) { const d = toDate(s); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; }
function diffDays(a, b) { return Math.round((toDate(b) - toDate(a)) / 86400000); }
const WD = ['일', '월', '화', '수', '목', '금', '토'];
function fmt(s) { const d = toDate(s); return `${d.getMonth() + 1}.${d.getDate()}.(${WD[d.getDay()]})`; }
function fmtShort(s) { const d = toDate(s); return `${d.getMonth() + 1}.${d.getDate()}.`; }
function mins(sec) { const m = Math.round((sec || 0) / 60); return m >= 60 ? `${Math.floor(m / 60)}시간 ${m % 60}분` : `${m}분`; }
function clock(sec) { const s = Math.abs(Math.round(sec)); return `${sec < 0 ? '-' : ''}${pad(Math.floor(s / 60))}:${pad(s % 60)}`; }
function mondayOf(s) { const d = toDate(s); const w = (d.getDay() + 6) % 7; return addDays(s, -w); }

/* ---------- 저장 ---------- */
function blankState() {
  return { version: 2, progress: {}, wrong: {}, sessions: {}, bookmarks: {}, log: {}, exams: [], settings: { fs: 'm', theme: 'auto' }, onboarded: false, lastBackup: null, created: todayStr(), stamp: {} };
}
function upgrade(s) {
  const b = blankState();
  for (const k of Object.keys(b)) if (s[k] === undefined) s[k] = b[k];
  s.settings = Object.assign({}, b.settings, s.settings || {});
  s.version = 2;
  return s;
}
function loadState() {
  try { const s = JSON.parse(localStorage.getItem(STORE_KEY)); if (s && s.progress) return upgrade(s); } catch (e) {}
  return blankState();
}
function saveState() {
  state.updated = new Date().toISOString();
  stampChanges();
  persistLocal();
  scheduleSync(1500);
}
function persistLocal() {
  try { localStorage.setItem(STORE_KEY, JSON.stringify(state)); } catch (e) { if (!SYNC.col) toast('이 기기에 저장하지 못했습니다. 기록을 내보내 두세요.'); }
}

/* ---------- 기기 간 동기화(Claude 계정에 저장 · 폰과 PC가 같은 기록) ----------
   블록마다 문서 1개(진도·오답·이어하기·북마크) + meta 문서 1개(공부 시간·실전 기록·설정).
   각 문서에 마지막 변경 시각(at)을 두고, 더 최근 쪽을 택한다. 공부 시간·실전 기록은 합친다. */
const SYNC = { col: null, last: {}, busy: false, timer: 0, metaAt: 0, status: 'local', savedAt: 0 };
let PREV = null;
const dkey = id => /^[A-Za-z0-9_.~:@+-]+$/.test(id) ? id : 'x' + [...id].map(c => c.codePointAt(0).toString(16)).join('-');
function dkeyBack(k) { return k[0] === 'x' && k.includes('-') ? String.fromCodePoint(...k.slice(1).split('-').map(h => parseInt(h, 16))) : k; }
function docsOf(s) {
  const out = {};
  const ids = new Set([...Object.keys(s.progress), ...Object.keys(s.wrong), ...Object.keys(s.sessions), ...Object.keys(s.bookmarks)]);
  for (const id of ids) out[dkey(id)] = JSON.stringify({ p: s.progress[id] || null, w: s.wrong[id] || null, s: s.sessions[id] || null, b: !!s.bookmarks[id] });
  out.meta = JSON.stringify({ log: s.log, exams: s.exams.slice(-300), settings: s.settings, onboarded: s.onboarded, lastBackup: s.lastBackup, created: s.created });
  return out;
}
function stampChanges() {
  const docs = docsOf(state); const now = Date.now();
  if (PREV) for (const [id, j] of Object.entries(docs)) if (PREV[id] !== j) state.stamp[id] = now;
  PREV = docs;
  return docs;
}
function applyDoc(key, o, newer) {
  const id = dkeyBack(key);
  if (id === 'meta') {
    for (const [d, v] of Object.entries(o.log || {})) { const c = logOf(d); c.sec = Math.max(c.sec || 0, v.sec || 0); c.n = Math.max(c.n || 0, v.n || 0); }
    const seen = new Set(state.exams.map(e => e.at));
    for (const e of o.exams || []) if (!seen.has(e.at)) state.exams.push(e);
    state.exams.sort((a, b) => (a.at || 0) - (b.at || 0));
    if (newer) { if (o.settings) state.settings = Object.assign({}, state.settings, o.settings); state.onboarded = !!o.onboarded || state.onboarded; if (o.lastBackup) state.lastBackup = o.lastBackup; if (o.created && o.created < state.created) state.created = o.created; }
    return;
  }
  if (!newer) return;
  const set = (k, v) => { if (v) state[k][id] = v; else delete state[k][id]; };
  set('progress', o.p); set('wrong', o.w); set('sessions', o.s); set('bookmarks', o.b ? true : null);
}
function scheduleSync(ms) {
  if (!SYNC.col) return;
  clearTimeout(SYNC.timer); SYNC.timer = setTimeout(flushSync, ms);
}
async function flushSync(force) {
  if (!SYNC.col) return;
  if (SYNC.busy) return scheduleSync(1000);
  SYNC.busy = true;
  let wait = 0;
  try {
    const docs = docsOf(state);
    for (const [id, j] of Object.entries(docs)) {
      if (SYNC.last[id] === j) continue;
      if (id === 'meta' && !force && Date.now() - SYNC.metaAt < 60000) { wait = 60000 - (Date.now() - SYNC.metaAt); continue; }
      const at = Date.now();
      await SYNC.col.doc(id).set({ j, at });
      SYNC.last[id] = j; state.stamp[id] = at;
      if (id === 'meta') SYNC.metaAt = at;
    }
    SYNC.status = 'ok'; SYNC.savedAt = Date.now();
    persistLocal();
  } catch (e) {
    SYNC.status = 'err'; wait = 15000;
  } finally { SYNC.busy = false; }
  if (wait) scheduleSync(wait);
  paintSync();
}
async function syncStart() {
  if (!window.claude || typeof claude.use !== 'function') return;
  try {
    const [db, user] = await Promise.all([claude.use('db'), claude.use('user')]);
    if (!db || !user) return;
    const uid = await user.id(); if (!uid) return;
    const col = db.collection('data/users/' + uid);
    SYNC.status = 'loading'; paintSync();
    let ready = false;
    const slow = setTimeout(() => { if (!ready) { SYNC.status = 'slow'; paintSync(); } }, 10000);
    col.onSnapshot(snap => {
      let changed = false;
      for (const d of snap.docs) {
        const v = d.data(); if (!v || typeof v.j !== 'string') continue;
        SYNC.last[d.id] = v.j;
        const newer = (v.at || 0) > (state.stamp[d.id] || 0);
        if (!newer && d.id !== 'meta') continue;
        try { applyDoc(d.id, JSON.parse(v.j), newer); if (newer) state.stamp[d.id] = v.at; changed = true; } catch (e) {}
      }
      if (changed) { PREV = docsOf(state); persistLocal(); if (view.name === 'home') keepScroll(render); }
      if (!snap.metadata.fromCache && !ready) { ready = true; clearTimeout(slow); SYNC.col = col; SYNC.status = 'ok'; flushSync(); }
      paintSync();
    }, () => { clearTimeout(slow); SYNC.status = 'err'; SYNC.col = null; paintSync(); });
  } catch (e) { SYNC.status = 'err'; paintSync(); }
}
function syncText() {
  return { local: '이 기기에만 저장', loading: '계정에서 기록을 불러오는 중…', slow: '계정 연결이 늦습니다 — 이 기기에 먼저 저장 중', ok: `계정에 자동 저장 · 폰·PC 같은 기록${SYNC.savedAt ? ' · ' + new Date(SYNC.savedAt).toTimeString().slice(0, 5) : ''}`, err: '계정 저장 실패 — 이 기기에 저장 중(연결되면 다시 시도)' }[SYNC.status];
}
function paintSync() { const el = document.getElementById('syncline'); if (el) { el.textContent = syncText(); el.className = 'syncline ' + SYNC.status; } }
let state = loadState();
if (!state.stamp) state.stamp = {};
let DATA = null;
const byId = {};
const SEARCH = {}, SNIP = {};

/* ---------- 텍스트 ---------- */
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function rich(s) { return esc(s).replace(/==(.+?)==/g, '<mark>$1</mark>').replace(/〔(.+?)〕/g, '<span class="itag">$1</span>'); }
const plain = s => String(s ?? '').replace(/==/g, '').replace(/〔(.+?)〕/g, '$1');
const stars = n => '★'.repeat(n);

/* ---------- 아이콘(선 아이콘, 단색) ---------- */
const ICON = {
  today: '<path d="M4 6h16M4 12h16M4 18h10"/>',
  list: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8M8 13h8M8 17h5"/>',
  wrong: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.5"/>',
  exam: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6"/>',
  stats: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  back: '<path d="M15 5l-7 7 7 7"/>',
  mark: '<path d="M6 3h12v18l-6-4-6 4z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  play: '<path d="M8 5l11 7-11 7z"/>',
  pause: '<path d="M8 5v14M16 5v14"/>',
};
function icon(k, filled) { return `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true" ${filled ? 'fill="currentColor"' : 'fill="none"'} stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON[k]}</svg>`; }

/* ---------- 일정 ---------- */
function prog(id) { return state.progress[id] || null; }
function isLearned(id) { const p = prog(id); return !!(p && p.learnedOn); }
let SLOTS = [];
function nextNew(today) {
  const open = SLOTS.filter(s => s.ids.some(id => !isLearned(id)));
  const due = open.filter(s => s.date <= today);
  const cur = due[0] || null;
  const doneToday = DATA.blocks.filter(b => prog(b.id) && prog(b.id).learnedOn === today).map(b => b.id);
  const ahead = !cur ? (open[0] || null) : null;
  return { cur, lateBy: cur ? diffDays(cur.date, today) : 0, ahead, doneToday };
}
function dueReviews(today) {
  return DATA.blocks.filter(b => { const p = prog(b.id); return p && p.learnedOn && p.due && p.due <= today && lastDate(p) !== today; })
    .sort((a, b) => (prog(a.id).due.localeCompare(prog(b.id).due)) || a.plan.seq - b.plan.seq);
}
function reviewedToday(today) {
  return DATA.blocks.filter(b => { const p = prog(b.id); return p && p.history.some(h => h.date === today && h.mode === 'review'); });
}
const lastDate = p => (p && p.history && p.history.length ? p.history[p.history.length - 1].date : '');
function weekIndex(today) {
  for (let i = 0; i < WEEK_RANGES.length; i++) if (today >= WEEK_RANGES[i][0] && today <= WEEK_RANGES[i][1]) return i;
  return today < WEEK_RANGES[0][0] ? 0 : WEEK_RANGES.length - 1;
}
function todayQueue(today) {
  const nn = nextNew(today);
  const rv = dueReviews(today);
  const newIds = nn.cur ? nn.cur.ids.filter(id => !isLearned(id)) : [];
  const rvFirst = rv.length && (nn.lateBy > 0 || !newIds.length); // 밀린 날은 복습 먼저(일정표 규칙 ①)
  const q = rvFirst ? rv.map(b => b.id).concat(newIds) : newIds.concat(rv.map(b => b.id));
  return { nn, rv, newIds, rvFirst, q };
}
function statusChip(b, today) {
  const p = prog(b.id);
  if (!p || !p.learnedOn) return b.plan.date < today ? '<span class="chip late">밀림</span>' : '<span class="chip">' + fmtShort(b.plan.date) + '</span>';
  if (p.due && p.due <= today && lastDate(p) !== today) return '<span class="chip due">복습</span>';
  if (p.stage >= 3) return '<span class="chip done">1·3·7 끝</span>';
  return `<span class="chip done">${fmtShort(p.due)} 복습</span>`;
}
function stageDots(b) {
  const p = prog(b.id); const st = p && p.learnedOn ? p.stage + 1 : 0;
  return `<span class="dots" aria-label="진도 ${st}/4">${[0, 1, 2, 3].map(i => `<i class="${i < st ? 'on' : ''}"></i>`).join('')}</span>`;
}

/* ---------- 채점 → 다음 복습일 ---------- */
function applyResult(b, mode, outline, kw) {
  const today = todayStr();
  const p = state.progress[b.id] || (state.progress[b.id] = { learnedOn: null, stage: 0, due: null, history: [] });
  const rate = x => (x.total ? x.ok / x.total : 1);
  const pass = rate(outline) >= PASS && rate(kw) >= PASS;
  let msg;
  if (mode === 'new' || !p.learnedOn) {
    p.learnedOn = today; p.stage = 0; p.due = addDays(today, INTERVALS[0]);
    msg = '처음 공부한 날이라 점수와 관계없이 내일 첫 복습입니다(1·3·7일 중 1일).';
  } else if (mode === 'review') {
    if (pass) {
      p.stage += 1;
      if (p.stage >= INTERVALS.length) {
        p.due = today < REST_UNTIL ? REST_UNTIL : addDays(today, 7);
        msg = today < REST_UNTIL ? '1·3·7일 복습을 모두 통과해 6주 2회전(1.18.)까지 쉽니다.' : '통과 — 7일 뒤 다시 봅니다.';
      } else {
        p.due = addDays(today, INTERVALS[p.stage]);
        msg = `맞음 — 간격을 ${INTERVALS[p.stage]}일로 늘립니다.`;
      }
    } else {
      p.due = addDays(today, 1);
      msg = '80%에 못 미쳐 내일 다시 봅니다(간격 유지).';
    }
  } else {
    msg = '복습일 전 추가 연습이라 복습 일정은 그대로입니다. 틀린 것은 오답노트에 반영했습니다.';
  }
  p.history.push({ date: today, mode, outline, kw, pass });
  const lg = logOf(today); lg.n = (lg.n || 0) + 1;
  saveState();
  return { pass, msg, due: p.due, stage: p.stage };
}

/* ---------- 오답노트 ---------- */
function wrongOf(id) { return state.wrong[id] || (state.wrong[id] = { kw: {}, ol: {} }); }
function noteKw(id, idx, v) {
  const w = wrongOf(id);
  if (v === 'ng') { const e = w.kw[idx] || { n: 0 }; e.n += 1; e.d = todayStr(); w.kw[idx] = e; }
  else delete w.kw[idx];
}
function noteOl(id, idx, v) {
  const w = wrongOf(id);
  if (v === 'ng') w.ol[idx] = { d: todayStr() }; else delete w.ol[idx];
}
function wrongCounts() {
  let kw = 0, ol = 0, blocks = 0;
  for (const [id, w] of Object.entries(state.wrong)) {
    if (!byId[id]) continue;
    const a = Object.keys(w.kw).length, c = Object.keys(w.ol).length;
    kw += a; ol += c; if (a || c) blocks++;
  }
  return { kw, ol, blocks };
}

/* ---------- 공부 시간 ---------- */
function logOf(d) { return state.log[d] || (state.log[d] = { sec: 0, n: 0 }); }
const STUDY_VIEWS = new Set(['block', 'exam', 'drill']);
let tickSave = 0;
setInterval(() => {
  if (!DATA || document.visibilityState !== 'visible' || !STUDY_VIEWS.has(view.name)) return;
  if (Date.now() - lastTouch > 5 * 60 * 1000) return; // 5분 넘게 손대지 않으면 세지 않음
  logOf(todayStr()).sec += 5;
  if (++tickSave % 6 === 0) saveState();
}, 5000);
let lastTouch = Date.now();
['pointerdown', 'keydown', 'scroll'].forEach(ev => window.addEventListener(ev, () => { lastTouch = Date.now(); }, { passive: true }));

/* ---------- 화면 설정 ---------- */
function applySettings() {
  const s = state.settings;
  document.documentElement.dataset.fs = s.fs;
  const dark = s.theme === 'dark' || (s.theme === 'auto' && window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  const m = document.querySelector('meta[name=theme-color]'); if (m) m.content = dark ? '#121417' : '#ffffff';
}
if (window.matchMedia) matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', applySettings);

/* ---------- 라우팅 ---------- */
const app = document.getElementById('app');
if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
let view = { name: 'home', tab: 'today' };
let homeTab = 'today';
function go(v) { view = v; render(); window.scrollTo(0, 0); }
window.addEventListener('popstate', () => {
  if (view.name !== 'home') { leaveStudy(); view = { name: 'home', tab: homeTab }; render(); window.scrollTo(0, 0); }
});
function pushView(v) { try { history.pushState({ inner: 1 }, ''); } catch (e) {} go(v); }
function goHome() {
  if (history.state && history.state.inner) return history.back(); // popstate가 홈으로 돌려놓음
  leaveStudy(); view = { name: 'home', tab: homeTab }; render(); window.scrollTo(0, 0);
}
function leaveStudy() {
  if (view.name === 'block' && !view.done) saveSession();
  stopTimer();
  saveState();
}

function render() {
  if (!DATA) return;
  applySettings();
  if (view.name === 'home') renderHome();
  else if (view.name === 'block') renderBlock();
  else if (view.name === 'exam') renderExam();
  else if (view.name === 'drill') renderDrill();
  const hd = app.querySelector('.top'); if (hd) document.documentElement.style.setProperty('--hh', hd.offsetHeight + 'px');
  if (view.name === 'block' && view.tab === 'cloze' && !view.done) scrollToCur(false);
}

/* ---------- 홈(하단 탭) ---------- */
const NAV = [['today', '오늘', 'today'], ['all', '전체', 'list'], ['wrong', '오답노트', 'wrong'], ['exam', '실전', 'exam'], ['me', '기록', 'stats']];
function renderHome() {
  const tab = view.tab || 'today'; homeTab = tab;
  const today = todayStr();
  const dleft = diffDays(today, EXAM);
  let body = '', title = '';
  if (tab === 'today') { title = '오늘'; body = homeToday(today); }
  else if (tab === 'all') { title = '전체 100블록'; body = homeAll(today); }
  else if (tab === 'wrong') { title = '오답노트'; body = homeWrong(); }
  else if (tab === 'exam') { title = '실전 답안 연습'; body = homeExam(); }
  else { title = '기록 · 설정'; body = homeMe(today); }
  const wc = wrongCounts().kw;
  app.innerHTML = `
  <header class="top"><div class="wrap"><h1>${title}</h1><span class="dday" title="시험 ${fmt(EXAM)}">D-${dleft}</span></div></header>
  <main class="wrap pad-nav">${body}</main>
  <nav class="bnav"><div class="wrap">${NAV.map(([k, t, ic]) => `<button data-hometab="${k}" class="${tab === k ? 'on' : ''}" aria-label="${t}">${icon(ic)}<span>${t}</span>${k === 'wrong' && wc ? `<em>${wc > 99 ? '99+' : wc}</em>` : ''}</button>`).join('')}</div></nav>`;
  if (tab === 'all') {
    const inp = document.getElementById('q');
    if (inp) inp.addEventListener('input', e => { view.q = e.target.value; document.getElementById('allres').innerHTML = allResults(todayStr()); });
  }
}

function homeToday(today) {
  const wi = weekIndex(today);
  const [ws, we] = WEEK_RANGES[wi];
  const weekBlocks = DATA.blocks.filter(b => b.plan.date >= ws && b.plan.date <= we);
  const weekDone = weekBlocks.filter(b => isLearned(b.id)).length;
  const { nn, rv, newIds, rvFirst, q } = todayQueue(today);
  const doneT = nn.doneToday.length + reviewedToday(today).filter(b => prog(b.id).learnedOn !== today).length;
  const totalT = doneT + q.length;
  const lg = state.log[today] || { sec: 0 };
  const allDone = DATA.blocks.filter(b => isLearned(b.id)).length;
  let h = '';

  h += `<section class="hero">
    <div class="hero-top"><span>${fmt(today)} · ${wi + 1}주차</span><span>오늘 공부 ${mins(lg.sec)}</span></div>
    <div class="hero-main"><b>${doneT}</b><span>/ ${totalT} 블록</span></div>
    <div class="bar big"><i style="width:${totalT ? doneT / totalT * 100 : 100}%"></i></div>
    <div class="hero-sub">${q.length ? `남은 블록 ${q.length}개 · 새로 ${newIds.length} · 복습 ${rv.length}` : '오늘 할 일을 모두 끝냈습니다'}</div>
    <div class="hero-foot"><span>전체 진도 <b>${allDone}</b>/${DATA.blocks.length}</span><span class="minibar"><i style="width:${allDone / DATA.blocks.length * 100}%"></i></span><span>이번 주 <b>${weekDone}</b>/${weekBlocks.length}</span></div>
  </section>`;

  // 이어서 하기
  const resume = Object.entries(state.sessions).filter(([id, s]) => byId[id] && s.date === today && !s.finished).sort((a, b) => (b[1].at || 0) - (a[1].at || 0))[0];
  const firstId = q.length ? q[0] : null;
  if (resume && resume[0] !== firstId) {
    const [rid, rs] = resume; const tabName = { story: '큰 맥락', outline: '소제목', cloze: '핵심어 빈칸', answer: '모범답안' }[rs.tab] || '';
    const czp = rs.cz ? ` ${Object.keys(rs.cz.marks || {}).length}/${rs.cz.total}` : '';
    h += `<button class="resume" data-open="${rid}"><small>이어서 하기</small><b>${esc(rid)} ${esc(byId[rid].title)}</b><span>${tabName}${rs.tab === 'cloze' ? czp : ''} 에서 멈춤</span></button>`;
  }

  const first = q.length ? byId[q[0]] : null;
  if (first) {
    let lab = rv.some(b => b.id === first.id) ? `복습 · ${prog(first.id).stage + 1}번째` : '새로 외우기';
    const rs = state.sessions[first.id];
    if (rs && rs.date === today && !rs.finished && (rs.tab !== 'story' || rs.outlineDraft)) lab = '이어서 하기 · ' + lab;
    h += `<button class="primary" data-open="${first.id}"><small>${lab} · ${first.kind} ${first.points}점${rvFirst && nn.lateBy > 0 ? ' · 밀린 날은 복습 먼저' : ''}</small><span>${esc(first.id)} ${esc(first.title)}</span><em>시작 ›</em></button>`;
  } else if (nn.ahead) {
    h += `<button class="primary alt" data-open="${nn.ahead.ids.find(id => !isLearned(id))}"><small>오늘 할 일 끝 · 여유가 있으면</small><span>다음 블록 미리 하기 (${fmt(nn.ahead.date)} 예정분)</span><em>›</em></button>`;
  }
  if (!state.onboarded) {
    h += `<div class="card onboard"><h3>이렇게 씁니다</h3>
      <ol><li><b>파란 버튼</b>을 누르면 오늘 할 블록이 열립니다.</li>
      <li>블록마다 <b>① 큰 맥락 → ② 소제목 → ③ 핵심어 빈칸 → ④ 모범답안</b> 순서로 넘깁니다. 하단 버튼만 누르면 됩니다.</li>
      <li>채점이 끝나면 <b>다음 복습일이 자동</b>으로 잡히고, 모른 핵심어는 <b>오답노트</b>에 모입니다.</li>
      <li>중간에 나가도 <b>이어서 하기</b>로 그 자리부터 계속합니다.</li></ol>
      <button class="secondary" data-act="onboarded">알겠습니다</button></div>`;
  }

  const wc = wrongCounts();
  if (wc.kw) h += `<button class="secondary" data-act="drillAll">오답 핵심어 ${wc.kw}개 모아 풀기</button>`;

  // 이번 주
  const mon = mondayOf(today);
  const days = [...Array(7)].map((_, i) => addDays(mon, i));
  h += `<div class="section-h">이번 주 · 목표 ${esc(WEEK_NOTE[wi])} <span class="r">${weekDone}/${weekBlocks.length}</span></div>
    <div class="week">${days.map(d => {
      const plan = DATA.blocks.filter(b => b.plan.date === d);
      const done = plan.filter(b => isLearned(b.id)).length;
      const studied = (state.log[d] && (state.log[d].n || state.log[d].sec > 60));
      const cls = plan.length && done === plan.length ? 'full' : done ? 'part' : studied ? 'part' : '';
      return `<div class="wd ${d === today ? 'now' : ''} ${cls}"><span>${WD[toDate(d).getDay()]}</span><i>${plan.length ? done + '/' + plan.length : studied ? '✓' : '·'}</i></div>`;
    }).join('')}</div>`;

  if (rv.length) {
    h += `<div class="section-h">오늘 복습 · 1·3·7일 <span class="r">${rv.length}</span></div>`;
    h += '<div class="list">' + rv.map(b => itemRow(b, today, true)).join('') + '</div>';
  }
  h += `<div class="section-h">오늘 새로 외울 블록${nn.cur ? ` · 일정 ${fmt(nn.cur.date)}` : ''}</div>`;
  if (nn.cur && nn.lateBy > 0) h += `<div class="note-line">일정보다 ${nn.lateBy}일 늦었습니다. 건너뛰지 않고 이 순서대로 이어 갑니다.</div>`;
  if (nn.cur) h += '<div class="list">' + nn.cur.ids.map(id => itemRow(byId[id], today)).join('') + '</div>';
  else h += '<div class="empty">오늘 새로 외울 블록은 없습니다.</div>';
  const doneRows = nn.doneToday.filter(id => !(nn.cur && nn.cur.ids.includes(id)));
  if (doneRows.length) h += `<div class="section-h">오늘 끝낸 블록</div><div class="list">${doneRows.map(id => itemRow(byId[id], today)).join('')}</div>`;
  h += `<p class="note-line" style="margin-top:16px">일정이 밀리면 새 블록을 미루고 복습을 지킵니다(공부 일정표 규칙 ①).</p>`;
  return h;
}
function itemRow(b, today, review) {
  const p = prog(b.id);
  let sub = `${b.kind} ${b.points}점 · ${stars(b.stars)}`;
  if (review && p) sub += ` · ${p.stage + 1}번째 복습${p.due < today ? ` (${fmtShort(p.due)}부터 밀림)` : ''}`;
  const bm = state.bookmarks[b.id] ? '<span class="bm">' + icon('mark', true) + '</span>' : '';
  return `<button class="item" data-open="${b.id}"><span class="id">${esc(b.id)}</span><span class="t">${esc(b.title)}${bm}<small>${sub}</small></span><span class="rt">${statusChip(b, today)}${stageDots(b)}</span></button>`;
}

/* 전체 */
const FILTERS = [['all', '전체'], ['3', '★★★'], ['2', '★★'], ['논술', '논술'], ['용어', '용어'], ['todo', '안 한 것'], ['ing', '복습 중'], ['weak', '약점'], ['bm', '북마크']];
function homeAll(today) {
  const f = view.filter || 'all';
  return `<div class="searchbox">${icon('search')}<input id="q" type="search" placeholder="번호 · 제목 · 핵심어로 찾기 (예: 빈집, 130%)" value="${esc(view.q || '')}" autocomplete="off" enterkeyhint="search"></div>
    <div class="filter">${FILTERS.map(([k, t]) => `<button data-filter="${k}" class="${f === k ? 'on' : ''}">${t}</button>`).join('')}</div>
    <div id="allres">${allResults(today)}</div>`;
}
function allResults(today) {
  const f = view.filter || 'all';
  const q = (view.q || '').trim().toLowerCase();
  const weak = id => { const w = state.wrong[id]; const p = prog(id); return (w && (Object.keys(w.kw).length >= 3 || Object.keys(w.ol).length)) || (p && p.history.length && !p.history[p.history.length - 1].pass && p.history[p.history.length - 1].mode !== 'new'); };
  let list = DATA.blocks.filter(b => {
    if (f === '3' && b.stars !== 3) return false;
    if (f === '2' && b.stars !== 2) return false;
    if ((f === '논술' || f === '용어') && b.kind !== f) return false;
    if (f === 'todo' && isLearned(b.id)) return false;
    if (f === 'ing' && !(isLearned(b.id) && prog(b.id).stage < 3)) return false;
    if (f === 'weak' && !weak(b.id)) return false;
    if (f === 'bm' && !state.bookmarks[b.id]) return false;
    if (q && !SEARCH[b.id].includes(q)) return false;
    return true;
  });
  let h = `<div class="note-line">${list.length}개 블록</div>`;
  if (q) {
    h += '<div class="list">' + list.map(b => {
      const s = SNIP[b.id].includes(q) ? SNIP[b.id] : SEARCH[b.id]; const i = s.indexOf(q);
      const snip = i >= 0 ? s.slice(Math.max(0, i - 18), i + q.length + 30) : '';
      return itemRow(b, today).replace('</small>', `</small><small class="snip">…${esc(snip).replace(esc(q), `<mark>${esc(q)}</mark>`)}…</small>`);
    }).join('') + '</div>';
    if (!list.length) h += '<div class="empty">찾는 낱말이 없습니다.</div>';
    return h;
  }
  let curW = -1;
  for (const b of list) {
    const wi = weekIndex(b.plan.date);
    if (wi !== curW) {
      if (curW >= 0) h += '</div>';
      curW = wi;
      const wb = DATA.blocks.filter(x => weekIndex(x.plan.date) === wi);
      h += `<div class="section-h">${wi + 1}주차 · ${fmtShort(WEEK_RANGES[wi][0])}~${fmtShort(WEEK_RANGES[wi][1])} <span class="r">${wb.filter(x => isLearned(x.id)).length}/${wb.length}</span></div><div class="list">`;
    }
    h += itemRow(b, today);
  }
  if (curW >= 0) h += '</div>';
  if (!list.length) h += '<div class="empty">해당하는 블록이 없습니다.</div>';
  h += '<p class="note-line">★★ 51블록의 날짜(1.11.~1.17.)는 일정표에 순서만 있어 하루 7~8블록으로 나눈 값입니다.</p>';
  return h;
}

/* 오답노트 */
function homeWrong() {
  const wc = wrongCounts();
  let h = `<div class="stats">
    <div class="stat"><b>${wc.kw}</b><span>모른 핵심어</span></div>
    <div class="stat"><b>${wc.ol}</b><span>놓친 소제목</span></div>
    <div class="stat"><b>${wc.blocks}</b><span>블록</span></div></div>`;
  if (!wc.kw && !wc.ol) return h + '<div class="empty">아직 오답이 없습니다. 핵심어 빈칸에서 「모름」, 소제목에서 「×」를 누른 것이 여기에 모입니다.</div>';
  if (wc.kw) h += `<button class="primary" data-act="drillAll"><small>여러 블록의 모른 핵심어를 한 장씩</small><span>오답 핵심어 ${wc.kw}개 모아 풀기</span><em>›</em></button>
    <p class="note-line">카드에서 「앎」을 누르면 오답노트에서 빠지고, 「모름」이면 남습니다. 복습 일정은 바꾸지 않습니다.</p>`;
  const rows = Object.entries(state.wrong).filter(([id, w]) => byId[id] && (Object.keys(w.kw).length || Object.keys(w.ol).length))
    .sort((a, b) => (Object.keys(b[1].kw).length + Object.keys(b[1].ol).length * 2) - (Object.keys(a[1].kw).length + Object.keys(a[1].ol).length * 2));
  h += '<div class="section-h">블록별</div>';
  for (const [id, w] of rows) {
    const b = byId[id]; const cz = clozeOf(b);
    const kws = Object.keys(w.kw).map(Number).sort((x, y) => x - y).map(i => cz.texts[i]).filter(Boolean);
    const ols = Object.keys(w.ol).map(Number).sort((x, y) => x - y).map(i => b.outline[i] && b.outline[i].text).filter(Boolean);
    h += `<div class="wcard">
      <div class="wh"><button class="link" data-open="${id}"><b>${esc(id)}</b> ${esc(b.title)}</button>${Object.keys(w.kw).length ? `<button class="mini" data-drill="${id}">풀기 ${Object.keys(w.kw).length}</button>` : ''}</div>
      ${ols.length ? `<div class="wl"><span class="wt">소제목</span>${ols.map(t => `<span class="tagx">${esc(t)}</span>`).join('')}</div>` : ''}
      ${kws.length ? `<div class="wl"><span class="wt">핵심어</span>${kws.map(t => `<span class="tagx ng">${esc(t)}</span>`).join('')}</div>` : ''}
    </div>`;
  }
  return h;
}

/* 실전 */
function homeExam() {
  const learned = DATA.blocks.filter(b => isLearned(b.id));
  let h = `<div class="card"><h3>시험처럼 쓰고, 목차·핵심어로 자기 채점</h3>
    <p>문제만 보고 <b>종이나 굿노트에 답안을 씁니다</b>. 시간은 문항당 논술 25분, 용어(단답) 10분(교시당 100분 기준)으로 잽니다. 다 쓰면 목차와 핵심어를 넣었는지 체크합니다.</p></div>
    <div class="grid2">
      <button class="tile" data-act="examRand" data-kind="논술"><b>논술 1문</b><span>25분 · ${learned.filter(b => b.kind === '논술').length ? '공부한 블록 중' : '전체 중'} 무작위</span></button>
      <button class="tile" data-act="examRand" data-kind="용어"><b>용어 1문</b><span>10분 · ${learned.filter(b => b.kind === '용어').length ? '공부한 블록 중' : '전체 중'} 무작위</span></button>
    </div>
    <p class="note-line">특정 블록으로 연습하려면 블록 화면 위쪽의 「실전」을 누르세요.</p>`;
  const ex = state.exams.slice().reverse().slice(0, 20);
  h += '<div class="section-h">최근 연습</div>';
  if (!ex.length) h += '<div class="empty">아직 기록이 없습니다.</div>';
  else h += '<div class="list">' + ex.map(e => {
    const b = byId[e.id]; if (!b) return '';
    const pc = x => x.total ? Math.round(x.ok / x.total * 100) : 0;
    return `<button class="item" data-exam="${e.id}"><span class="id">${esc(e.id)}</span><span class="t">${esc(b.title)}<small>${e.variant ? '실전형 · ' : ''}${fmt(e.date)} · ${clock(e.sec)} 사용 · 목차 ${pc(e.outline)}% · 핵심어 ${pc(e.kw)}%</small></span></button>`;
  }).join('') + '</div>';
  return h;
}

/* 기록 · 설정 */
function homeMe(today) {
  const learned = DATA.blocks.filter(b => isLearned(b.id));
  const passed = learned.filter(b => prog(b.id).stage >= 3).length;
  const days = Object.entries(state.log).filter(([, v]) => v.sec >= 60 || v.n);
  const totalSec = Object.values(state.log).reduce((a, v) => a + (v.sec || 0), 0);
  const recent = DATA.blocks.flatMap(b => (prog(b.id) ? prog(b.id).history : []).map(x => x)).sort((a, b) => b.date.localeCompare(a.date)).slice(0, 20);
  const avg = k => recent.length ? Math.round(recent.reduce((a, x) => a + (x[k].total ? x[k].ok / x[k].total : 1), 0) / recent.length * 100) : null;
  let h = `<div class="stats four">
    <div class="stat"><b>${learned.length}<small>/100</small></b><span>공부한 블록</span><div class="bar"><i style="width:${learned.length}%"></i></div></div>
    <div class="stat"><b>${passed}</b><span>1·3·7 통과</span></div>
    <div class="stat"><b>${days.length}<small>일</small></b><span>공부한 날</span></div>
    <div class="stat"><b>${mins(totalSec)}</b><span>앱 공부 시간</span></div></div>`;
  if (recent.length) h += `<p class="note-line">최근 ${recent.length}회 평균 · 소제목 ${avg('outline')}% · 핵심어 ${avg('kw')}% (통과 기준 80%)</p>`;

  // 4주 달력(공부 시간)
  const start = addDays(mondayOf(today), -21);
  const cells = [...Array(28)].map((_, i) => addDays(start, i));
  const lvl = s => !s ? 0 : s < 300 ? 1 : s < 900 ? 2 : s < 1800 ? 3 : 4;
  h += `<div class="section-h">최근 4주 공부 시간</div>
    <div class="cal">${['월', '화', '수', '목', '금', '토', '일'].map(d => `<span class="ch">${d}</span>`).join('')}
    ${cells.map(d => { const v = state.log[d] || {}; return `<span class="cc l${lvl(v.sec)} ${d === today ? 'now' : ''} ${d > today ? 'fut' : ''}" title="${fmt(d)} ${mins(v.sec)} · 블록 ${v.n || 0}개"><i>${toDate(d).getDate()}</i></span>`; }).join('')}</div>
    <div class="legend"><span>없음</span><i class="cc l0"></i><i class="cc l1"></i><i class="cc l2"></i><i class="cc l3"></i><i class="cc l4"></i><span>30분 이상</span></div>`;

  // 단계 분포
  const dist = [['아직 안 함', 100 - learned.length], ['복습 1회째', learned.filter(b => prog(b.id).stage === 0).length], ['복습 2회째', learned.filter(b => prog(b.id).stage === 1).length], ['복습 3회째', learned.filter(b => prog(b.id).stage === 2).length], ['1·3·7 끝', passed]];
  h += `<div class="section-h">블록 단계</div><div class="hbars">${dist.map(([t, n]) => `<div class="hb"><span>${t}</span><div class="bar"><i style="width:${n}%"></i></div><b>${n}</b></div>`).join('')}</div>`;

  // 설정
  const s = state.settings;
  const seg = (key, opts) => `<div class="seg">${opts.map(([v, t]) => `<button data-set="${key}" data-v="${v}" class="${s[key] === v ? 'on' : ''}">${t}</button>`).join('')}</div>`;
  h += `<div class="section-h">화면</div>
    <div class="card"><div class="setrow"><span>글자 크기</span>${seg('fs', [['s', '작게'], ['m', '보통'], ['l', '크게'], ['xl', '아주 크게']])}</div>
    <div class="setrow"><span>화면 밝기</span>${seg('theme', [['auto', '자동'], ['light', '밝게'], ['dark', '어둡게']])}</div>
    <button class="secondary" data-act="showOnboard">사용법 다시 보기</button></div>`;
  h += renderBackup();
  return h;
}

/* ---------- 백업 ---------- */
function renderBackup() {
  const lb = state.lastBackup ? fmt(state.lastBackup.slice(0, 10)) : '아직 없음';
  const n = Object.values(state.progress).filter(p => p.learnedOn).length;
  const stale = !state.lastBackup || diffDays(state.lastBackup.slice(0, 10), todayStr()) >= 7;
  const cloud = SYNC.status !== 'local';
  return `<div class="section-h">기록 저장 · 백업</div>
  <div class="card">
    <p id="syncline" class="syncline ${SYNC.status}">${esc(syncText())}</p>
    <p>${cloud ? `공부 기록(${n}블록)은 Claude 계정에 저장되어 휴대폰·PC 어디서 열어도 이어집니다. 백업 파일은 만일을 위한 보관용입니다.` : `공부 기록(${n}블록)은 이 기기에만 저장됩니다.`} 마지막 백업: <b class="${stale && n && !cloud ? 'warn' : ''}">${lb}</b></p>
    <button class="secondary" data-act="export">백업 파일 내보내기</button>
    <button class="secondary" data-act="import">백업 파일 가져오기</button>
    <input type="file" id="importFile" accept="application/json,.json" hidden>
    <p class="small">가져오면 블록마다 더 최근에 공부한 쪽 기록으로 합칩니다.</p></div>
  <div class="card"><h3>자료 기준</h3>
    <p class="small">${esc(DATA.source)}. 법령·수치는 통합본 문구를 그대로 옮겼고, 「확인 필요」 표시도 원문 그대로입니다. 이야기 해설은 공부 순서판의 「이해용 해설」 원문입니다.</p></div>
  <div class="card"><h3>처음부터 다시</h3><p class="small">모든 공부 기록을 지웁니다. 되돌릴 수 없습니다.</p>
    <button class="secondary danger" data-act="reset">${resetArm ? '정말 지웁니다 — 한 번 더 누르세요' : '기록 모두 지우기'}</button></div>`;
}
async function doExport() {
  const name = `141회_암기기록_${todayStr().replace(/-/g, '')}.json`;
  const blob = new Blob([JSON.stringify({ app: 'pe141', exported: new Date().toISOString(), state }, null, 1)], { type: 'application/json' });
  const file = new File([blob], name, { type: 'application/json' });
  try {
    const dl = window.claude && typeof claude.use === 'function' ? await claude.use('downloads') : null;
    if (dl) await dl.save({ filename: name, data: await blob.text() });
    else if (navigator.canShare && navigator.canShare({ files: [file] })) { await navigator.share({ files: [file], title: name }); }
    else { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove(); }
    state.lastBackup = new Date().toISOString(); saveState(); toast('백업 파일을 만들었습니다'); render();
  } catch (e) { if (e && e.name !== 'AbortError') toast('내보내기를 하지 않았습니다'); }
}
function mergeState(inc) {
  inc = upgrade(inc);
  let changed = 0;
  for (const [id, p] of Object.entries(inc.progress || {})) {
    const cur = state.progress[id];
    if (!cur || lastDate(p) > lastDate(cur) || (lastDate(p) === lastDate(cur) && (p.history || []).length > (cur.history || []).length)) {
      state.progress[id] = p; if (inc.wrong[id]) state.wrong[id] = inc.wrong[id]; changed++;
    }
  }
  for (const [id, w] of Object.entries(inc.wrong)) if (!state.wrong[id]) state.wrong[id] = w;
  for (const [d, v] of Object.entries(inc.log)) { const c = logOf(d); c.sec = Math.max(c.sec || 0, v.sec || 0); c.n = Math.max(c.n || 0, v.n || 0); }
  Object.assign(state.bookmarks, inc.bookmarks);
  const seen = new Set(state.exams.map(e => e.at));
  for (const e of inc.exams) if (!seen.has(e.at)) state.exams.push(e);
  state.exams.sort((a, b) => (a.at || 0) - (b.at || 0));
  saveState();
  return changed;
}

/* ---------- 빈칸 자료(블록별 한 번만 계산) ---------- */
const CZ_CACHE = {};
function clozeOf(b) {
  if (CZ_CACHE[b.id]) return CZ_CACHE[b.id];
  const items = []; const texts = []; const where = [];
  let k = 0, h1 = '', h2 = '';
  const seg = (t, ii) => {
    const parts = [];
    String(t).split(/(==.+?==)/).forEach(p => {
      if (/^==.+==$/.test(p)) { parts.push({ blank: k, text: p.slice(2, -2) }); texts[k] = p.slice(2, -2); where[k] = ii; k++; }
      else if (p) parts.push({ text: plain(p) });
    });
    return parts;
  };
  for (const n of b.body) {
    if (n.t === 'h1') { h1 = n.text; h2 = ''; items.push({ t: 'h1', text: n.text }); continue; }
    if (n.t === 'h2') { h2 = n.text; items.push({ t: 'h2', text: n.text }); continue; }
    if ((n.t === 'b' || n.t === 'n') && /==/.test(n.text + n.label)) {
      const ii = items.length; const it = { t: 'line', num: n.num || '', h1, h2 };
      it.label = seg(n.label || '', ii); it.parts = seg(n.text, ii); items.push(it);
    } else if (n.t === 'table' && n.rows.slice(1).some(r => r.some(c => /==/.test(c)))) {
      const head = n.rows[0];
      for (const r of n.rows.slice(1)) {
        if (!r.some(c => /==/.test(c))) continue;
        const ii = items.length; const it = { t: 'row', h1, h2 };
        it.first = seg(r[0], ii); it.cells = r.slice(1).map((c, i) => ({ h: head[i + 1] || '', parts: seg(c, ii) })); items.push(it);
      }
    }
  }
  const out = []; const remap = {};
  items.forEach((it, i) => {
    if (it.t === 'h2' || it.t === 'h1') { const nx = items[i + 1]; if (it.t === 'h2' && !(nx && (nx.t === 'line' || nx.t === 'row'))) return; }
    remap[i] = out.length; out.push(it);
  });
  return (CZ_CACHE[b.id] = { items: out, total: k, texts, where: where.map(i => remap[i]) });
}

/* ---------- 블록 화면 ---------- */
const TABS = [['story', '큰 맥락'], ['outline', '소제목'], ['cloze', '핵심어'], ['answer', '모범답안']];
function openBlock(id, opts = {}) {
  const today = todayStr();
  const p = prog(id);
  const mode = !p || !p.learnedOn ? 'new' : (p.due && p.due <= today && lastDate(p) !== today ? 'review' : 'extra');
  const s = state.sessions[id];
  const v = { name: 'block', id, mode, tab: mode === 'review' ? 'outline' : 'story', outlineDraft: '', outlineShown: false, outlineMarks: {}, cz: null, czOnlyWrong: false, done: null, ansMode: 'all', hint: false };
  if (s && s.date === today && !s.finished && s.mode === mode && !opts.fresh) {
    Object.assign(v, { tab: s.tab, outlineDraft: s.outlineDraft || '', outlineShown: !!s.outlineShown, outlineMarks: s.outlineMarks || {}, czOnlyWrong: !!s.czOnlyWrong });
    if (s.cz) v.cz = { marks: s.cz.marks || {}, shown: {}, cur: s.cz.cur ?? 0, redo: s.cz.redo ? new Set(s.cz.redo) : null };
    v.resumed = s.tab !== 'story' || !!s.outlineDraft;
  }
  if (opts.tab) v.tab = opts.tab;
  pushView(v);
  if (v.resumed) toast('멈췄던 곳부터 이어서 합니다');
}
function saveSession() {
  if (view.name !== 'block') return;
  const b = byId[view.id];
  const cz = view.cz;
  state.sessions[view.id] = {
    date: todayStr(), at: Date.now(), mode: view.mode, tab: view.tab, finished: !!view.done,
    outlineDraft: view.outlineDraft, outlineShown: view.outlineShown, outlineMarks: view.outlineMarks, czOnlyWrong: view.czOnlyWrong,
    cz: cz ? { marks: cz.marks, cur: cz.cur, redo: cz.redo ? [...cz.redo] : null, total: clozeOf(b).total } : null,
  };
  // 오래된 이어하기 정리
  for (const [id, s] of Object.entries(state.sessions)) if (s.date !== todayStr()) delete state.sessions[id];
}
function renderBlock() {
  const b = byId[view.id];
  const modeTxt = { new: '새로 외우기', review: '복습', extra: '추가 연습' }[view.mode];
  let content = '';
  if (view.done) content = renderResult(b);
  else if (view.tab === 'story') content = renderStory(b);
  else if (view.tab === 'outline') content = renderOutline(b);
  else if (view.tab === 'cloze') content = renderCloze(b);
  else content = renderAnswer(b);
  const ti = TABS.findIndex(t => t[0] === view.tab);
  const tabs = TABS.map(([k, a], i) => `<button data-tab="${k}" class="${view.tab === k && !view.done ? 'on' : ''} ${i < ti || view.done ? 'past' : ''}"><i>${i + 1}</i>${a}</button>`).join('');
  const bm = !!state.bookmarks[b.id];
  app.innerHTML = `
  <header class="top"><div class="wrap"><button class="iconbtn" data-act="home" aria-label="뒤로">${icon('back')}</button>
    <h1>${esc(b.id)}<small>${modeTxt} · ${b.kind} ${b.points}점</small></h1>
    <button class="iconbtn txt" data-act="examThis">실전</button>
    <button class="iconbtn ${bm ? 'on' : ''}" data-act="bookmark" aria-label="북마크">${icon('mark', bm)}</button></div>
  ${view.done ? '' : `<nav class="steps"><div class="wrap">${tabs}</div></nav>`}</header>
  <main class="wrap pad-bottom">
    <div class="bhead"><div class="meta">${stars(b.stars)} · ${esc(b.trigger || '')}</div><h2>${esc(b.title)}</h2></div>
    ${content}
  </main>
  ${actionBar(b)}`;
  if (view.tab === 'outline' && !view.outlineShown && !view.done) {
    const ta = document.getElementById('outlineInput');
    if (ta) ta.addEventListener('input', e => { view.outlineDraft = e.target.value; });
  }
  if (!view.done) saveSession();
}
function qbox(b, sub) {
  return `<div class="qbox"><div class="lab">문제</div><div class="q">${esc(b.question)}</div>${sub ? `<div class="sub">${sub}</div>` : ''}</div>`;
}
const realHook = h => !!h && !/표 없음/.test(h);
const hookText = h => h.replace(/^(외우는\s*)?고리\s*/, '');
function hooksOf(b) { return b.story.steps.filter(s => realHook(s.hook)).map(s => ({ part: s.part, hook: s.hook })); }
/* 답안 분량: 「약 67행 · 3.0면 | 개요 22 : 주요내용 63 : 결론 15」 → 막대 */
function metaBar(b) {
  const m = /약\s*(\d+)행\s*·\s*([\d.]+)면\s*\|\s*(.+)$/.exec(b.answerMeta || '');
  if (!m) return b.answerMeta ? `<p class="small">분량 기준 · ${esc(b.answerMeta)}</p>` : '';
  const parts = m[3].split(':').map(x => /(\S+)\s+(\d+)/.exec(x.trim())).filter(Boolean).map(x => ({ n: x[1], v: +x[2] }));
  const tot = parts.reduce((a, x) => a + x.v, 0) || 1;
  return `<div class="metabar"><div class="mh"><span>답안 분량 기준</span><b>${esc(m[2])}면 · 약 ${esc(m[1])}행</b></div>
    <div class="mbar">${parts.map((x, i) => `<i class="s${i}" style="flex:${x.v}"></i>`).join('')}</div>
    <div class="mleg">${parts.map((x, i) => `<span><i class="s${i}"></i>${esc(x.n)} ${Math.round(x.v / tot * 100)}%</span>`).join('')}</div></div>`;
}
/* 상위 · 하위 블록 연결(통합본의 「상위 논술」 표시 기준) */
function parentOf(b) { const id = (b.parent || '').split(/\s/)[0]; return byId[id] && id !== b.id ? id : ''; }
function relBox(b) {
  const pid = parentOf(b);
  const kids = DATA.blocks.filter(x => parentOf(x) === b.id);
  if (!pid && !kids.length) return '';
  const row = (id, sub) => `<button class="relrow" data-open="${id}"><span class="id">${esc(id)}</span><span class="t">${esc(byId[id].title)}${sub ? `<small>${esc(sub)}</small>` : ''}</span><span class="rt">${statusChip(byId[id], todayStr())}</span></button>`;
  return `<div class="section-h">연결된 블록</div><div class="list">
    ${pid ? row(pid, '상위 논술 · 이 블록은 ' + b.parent.slice(pid.length).trim()) : ''}
    ${kids.map(x => row(x.id, '하위 용어 · ' + x.parent.slice(b.id.length).trim())).join('')}</div>`;
}
/* 결론 4줄 떠올리기 */
function conclRecall(b) {
  if (!b.conclusion.length) return '';
  return `<div class="section-h">결론 ${b.conclusion.length}줄 떠올리기 <span class="r">눌러서 확인</span></div>
    ${b.conclusion.map(c => `<button class="reveal concl" data-act="reveal"><div><b>${esc(c.label)}</b></div><div class="hint">무엇을 쓸지 떠올린 뒤 누르기</div><div class="a">${rich(c.text)}</div></button>`).join('')}`;
}
/* 한 장 요약: 목차 + 외우는 고리 + 결론 + TIP + 핵심어 */
function summaryHtml(b) {
  const cz = clozeOf(b);
  const bySec = []; let cur = null;
  cz.items.forEach((it, i) => { if (it.t === 'h1') { cur = { h: it.text, kw: [] }; bySec.push(cur); } });
  cz.texts.forEach((t, k) => {
    const it = cz.items[cz.where[k]];
    const sec = bySec.find(x => x.h === (it && it.h1)) || bySec[bySec.length - 1];
    if (sec && !sec.kw.includes(t)) sec.kw.push(t);
  });
  const hk = hooksOf(b);
  return `<div class="summary">
    <div class="sumcard"><div class="lab">목차</div>${b.outline.map(o => `<div class="so l${o.level}">${esc(o.text)}</div>`).join('')}</div>
    ${hk.length ? `<div class="sumcard"><div class="lab">외우는 고리</div>${hk.map(x => `<div class="sh"><small>${esc(x.part)}</small>${esc(hookText(x.hook))}</div>`).join('')}</div>` : ''}
    ${bySec.filter(x => x.kw.length && !(b.conclusion.length && /결론/.test(x.h))).map(x => `<div class="sumcard"><div class="lab">핵심어 · ${esc(x.h.replace(/^\d+\.\s*/, ''))} <span class="r">${x.kw.length}</span></div><div class="kwlist">${x.kw.map(t => `<span>${esc(t)}</span>`).join('')}</div></div>`).join('')}
    ${b.conclusion.length ? `<div class="sumcard"><div class="lab">결론</div>${b.conclusion.map(c => `<div class="sc"><b>${esc(c.label)}</b>${rich(c.text)}</div>`).join('')}</div>` : ''}
    ${b.tips.length ? `<div class="note k-TIP"><span class="tg">TIP 헷갈림</span>${b.tips.map(esc).join('<br>')}</div>` : ''}
  </div>`;
}
function renderStory(b) {
  const s = b.story;
  const steps = s.steps.map((st, i) => `
    <div class="sstep"><h3><span class="n">${'①②③④'[i]}</span>${esc(st.title)}<span class="part">${esc(st.part)}</span></h3>
    ${realHook(st.hook) ? `<div class="hook"><small>외우는 고리</small> ${esc(hookText(st.hook))}</div>` : ''}
    ${st.lines.some(l => l.startsWith('·')) ? '<ul>' + st.lines.map(l => `<li>${esc(l.replace(/^·\s*/, ''))}</li>`).join('') + '</ul>' : st.lines.map(l => `<p>${esc(l)}</p>`).join('')}</div>`).join('');
  return `<div class="story">
    ${qbox(b, b.basis ? '출제 근거 · ' + esc(b.basis) : '')}
    <div class="core"><span>한 줄 핵심</span>${esc(s.core)}</div>
    <div class="analogy"><span>비유</span>${esc(s.analogy)}</div>
    ${steps}
    ${b.tips.length ? `<div class="note k-TIP"><span class="tg">TIP 헷갈림</span>${b.tips.map(esc).join('<br>')}</div>` : ''}
    <h3 class="qh">확인 질문</h3>
    <button class="reveal" data-act="reveal"><div>${esc(s.quiz.q)}</div><div class="hint">눌러서 답 보기</div><div class="a">${esc(s.quiz.a)}</div></button>
    <p class="small">이해용 해설 — 답안 아님(공부 순서판 원문)</p>
    ${relBox(b)}</div>`;
}
function renderOutline(b) {
  if (!view.outlineShown) {
    const hk = hooksOf(b);
    return `${qbox(b)}
      <div class="guide">책을 덮었다고 생각하고, 문제만 보고 <b>목차(소제목)</b>를 적어 보세요. 몰라도 적습니다. 다 적으면 아래 「정답 대조」.</div>
      <textarea id="outlineInput" placeholder="예) 1. 개요&#10;1) …&#10;2) …&#10;2. 주요내용&#10;…">${esc(view.outlineDraft)}</textarea>
      ${hk.length ? (view.hint ? `<div class="hintbox"><span>외우는 고리</span>${hk.map(x => `<div><small>${esc(x.part)}</small> ${esc(hookText(x.hook))}</div>`).join('')}</div>` : `<button class="textbtn" data-act="hint">막히면 힌트: 외우는 고리 보기</button>`) : ''}
      ${metaBar(b)}`;
  }
  const rows = b.outline.map((o, i) => {
    const m = view.outlineMarks[i];
    return `<div class="oline l${o.level}"><span class="txt">${esc(o.text)}</span>
      <span class="mark"><button class="ok ${m === 'ok' ? 'on' : ''}" data-om="${i}" data-v="ok" aria-label="맞음">○</button><button class="ng ${m === 'ng' ? 'on' : ''}" data-om="${i}" data-v="ng" aria-label="틀림">×</button></span></div>`;
  }).join('');
  const marked = Object.keys(view.outlineMarks).length;
  return `<div class="guide">소제목마다 ○(맞음) · ×(틀림). 미리 ○가 된 것은 내가 쓴 글과 낱말이 겹친 항목이니 확인만 하세요. <b>${marked}/${b.outline.length}</b></div>
    ${view.outlineDraft.trim() ? `<details class="minebox"><summary>내가 적은 것 보기</summary><div class="mine">${esc(view.outlineDraft)}</div></details>` : ''}
    ${rows}
    <button class="textbtn" data-act="olAll">남은 것 모두 ○</button>
    ${conclRecall(b)}`;
}
function autoMarkOutline(b) {
  const mine = view.outlineDraft.replace(/\s+/g, '');
  b.outline.forEach((o, i) => {
    const words = o.text.replace(/^\d+[.)]\s*/, '').split(/[\s·,()「」—:]+/).filter(w => w.length >= 2);
    if (!words.length) return;
    const hit = words.filter(w => mine.includes(w)).length / words.length;
    if (hit >= 0.5) view.outlineMarks[i] = 'ok';
  });
}

/* 빈칸 */
function czState(b) {
  if (!view.cz) view.cz = { marks: {}, shown: {}, cur: 0, redo: null };
  if (!view.cz.shown) view.cz.shown = {};
  return view.cz;
}
function blankHtml(p, cz) {
  const st = cz.marks[p.blank] || (cz.shown[p.blank] ? 'shown' : '');
  const cls = `blank ${st} ${cz.cur === p.blank ? 'cur' : ''}`;
  return `<span role="button" tabindex="0" class="${cls}" data-blank="${p.blank}" aria-label="${st ? esc(p.text) : '빈칸'}">${esc(p.text)}</span>`;
}
function partsHtml(parts, cz) { return parts.map(p => p.blank !== undefined ? blankHtml(p, cz) : esc(p.text)).join(''); }
function renderCloze(b) {
  const cz = czState(b); const built = clozeOf(b);
  const total = built.total;
  if (!total) return '<div class="pending">이 블록에는 형광 핵심어가 없습니다.</div>';
  const ok = Object.values(cz.marks).filter(v => v === 'ok').length;
  const ng = Object.values(cz.marks).filter(v => v === 'ng').length;
  const only = view.czOnlyWrong;
  const hasNg = parts => parts.some(p => p.blank !== undefined && (cz.marks[p.blank] === 'ng' || (only && cz.redo && cz.redo.has(p.blank))));
  let html = `<div class="czbar"><div class="cz-count">앎 <b class="ok">${ok}</b> · 모름 <b class="ng">${ng}</b> · 남음 ${total - ok - ng} / ${total}${only ? ' · 틀린 것만' : ''}</div>
    <div class="bar split"><i class="ok" style="width:${ok / total * 100}%"></i><i class="ng" style="width:${ng / total * 100}%"></i></div></div>
    ${ok + ng ? '' : `<div class="guide">파란 테두리 빈칸의 핵심어를 떠올린 뒤 「정답 보기」 → <b style="color:var(--ok)">앎</b> / <b style="color:var(--ng)">모름</b>. 빈칸을 직접 눌러도 됩니다(채점한 빈칸을 다시 누르면 바뀜).</div>`}`;
  for (const it of built.items) {
    if (it.t === 'h1') { html += `<div class="cz-sec">${esc(it.text)}</div>`; continue; }
    if (it.t === 'h2') { html += `<div class="cz-sec l2">${esc(it.text)}</div>`; continue; }
    if (it.t === 'line') {
      const dim = only && !hasNg(it.label.concat(it.parts));
      const lab = it.label.length ? `<span class="lab">${it.num ? it.num + ' ' : ''}${partsHtml(it.label, cz)}</span>` : (it.num ? `<span class="lab">${it.num}</span>` : '');
      html += `<div class="cz-line ${dim ? 'dim' : ''}">${lab}${partsHtml(it.parts, cz)}</div>`;
    } else if (it.t === 'row') {
      const dim = only && !hasNg(it.first.concat(...it.cells.map(c => c.parts)));
      html += `<div class="cz-row ${dim ? 'dim' : ''}"><div class="rh">${partsHtml(it.first, cz)}</div>${it.cells.map(c => `<span class="cell"><span class="ch">${esc(c.h)}</span> ${partsHtml(c.parts, cz)}</span>`).join('')}</div>`;
    }
  }
  return html;
}
function czOrder() {
  const cz = view.cz; const arr = []; const total = clozeOf(byId[view.id]).total;
  for (let i = 0; i < total; i++) {
    if (view.czOnlyWrong) { if (cz.redo && cz.redo.has(i) && !cz.marks[i]) arr.push(i); }
    else if (!cz.marks[i]) arr.push(i);
  }
  return arr;
}
function czAdvance() {
  const cz = view.cz; const order = czOrder();
  const after = order.find(i => i > cz.cur);
  cz.cur = after !== undefined ? after : (order.length ? order[0] : -1);
}
function scrollToCur(smooth) {
  const el = document.querySelector('.blank.cur');
  if (!el) return;
  const r = el.getBoundingClientRect();
  if (r.top < 170 || r.bottom > window.innerHeight - 120) window.scrollTo({ top: window.scrollY + r.top - window.innerHeight * 0.38, behavior: smooth ? 'smooth' : 'auto' });
}

/* 모범답안 */
function answerHtml(b, mode) {
  let h = '<div class="ans' + (mode === 'hl' ? ' hlonly' : '') + '">'; let sec = 0;
  for (const n of b.body) {
    const has = /==/.test((n.text || '') + (n.label || '') + (n.rows ? n.rows.flat().join('') : ''));
    const k = has ? ' has' : '';
    if (n.t === 'h1') h += `<h3 class="h1" id="sec${sec++}">${esc(n.text)}</h3>`;
    else if (n.t === 'h2') h += `<h4 class="h2">${esc(n.text)}</h4>`;
    else if (n.t === 'b') h += `<div class="b${k}">${n.label ? `<span class="lab">${rich(n.label)}</span>` : ''}${rich(n.text)}</div>`;
    else if (n.t === 'n') h += `<div class="n${k}"><span class="lab">${n.num} ${rich(n.label)}</span>${rich(n.text)}</div>`;
    else if (n.t === 'note') h += `<div class="note k-${n.kind}${n.kind === 'TIP' ? ' has' : ''}"><span class="tg">${esc(n.tag)}</span>${n.sub ? `<span class="itag">${esc(n.sub)}</span>` : ''}${rich(n.text)}</div>`;
    else if (n.t === 'table') h += `<div class="tbl${k}"><table><thead><tr>${n.rows[0].map(c => `<th>${rich(c)}</th>`).join('')}</tr></thead><tbody>${n.rows.slice(1).map(r => `<tr>${r.map(c => `<td>${rich(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
    else if (n.t === 'fig') h += `<div class="fig has" data-act="zoom"><img src="data/img/${esc(n.img)}" alt="${esc((n.caption || '도식') + ': ' + n.text.map(plain).join(' / '))}" loading="lazy"><div class="zoom">눌러서 크게 보기</div></div>`;
  }
  return h + '</div>';
}
function renderAnswer(b) {
  const h1s = b.body.filter(n => n.t === 'h1').map(n => n.text);
  const m = view.ansMode || 'all';
  let h = qbox(b, b.practical ? '실전형 · ' + esc(b.practical) : '');
  h += `<div class="anstool"><div class="seg">${[['all', '전체'], ['hl', '형광 줄만'], ['sum', '한 장 요약']].map(([k, t]) => `<button data-ans="${k}" class="${m === k ? 'on' : ''}">${t}</button>`).join('')}</div>
    ${m === 'sum' ? '' : `<div class="jump">${h1s.map((t, i) => `<button data-jump="${i}">${esc(t.replace(/^\d+\.\s*/, ''))}</button>`).join('')}</div>`}</div>`;
  if (m === 'sum') { h += summaryHtml(b) + '<p class="small">시험 직전 · 자투리 복습용. 문구는 통합본 그대로입니다.</p>' + relBox(b); return h; }
  h += metaBar(b);
  h += answerHtml(b, m);
  h += '<p class="small">형광 = 득점 핵심어(파란 바탕). 답안지에는 본문 줄만 씁니다 — 참고 · 풀이 · TIP 줄은 이해용.</p>';
  h += relBox(b);
  return h;
}

/* ---------- 하단 버튼 ---------- */
function actionBar(b) {
  let btns = '';
  if (view.done) {
    const nx = nextInQueue(b.id);
    btns = nx ? `<button class="ghost" data-act="home">오늘 화면</button><button class="go" data-act="openNext" data-id="${nx}">다음 블록 ${esc(nx)} →</button>` : `<button class="go" data-act="home">오늘 화면으로</button>`;
  } else if (view.tab === 'story') btns = `<button class="go" data-tab="outline">다음: 소제목 떠올리기 →</button>`;
  else if (view.tab === 'outline') {
    if (!view.outlineShown) btns = `<button class="go" data-act="showOutline">정답 대조</button>`;
    else btns = `<button class="ghost" data-act="retryOutline">다시 쓰기</button><button class="go" data-tab="cloze">다음: 핵심어 빈칸 →</button>`;
  } else if (view.tab === 'cloze') {
    const cz = czState(b);
    const shown = cz.cur >= 0 && cz.shown[cz.cur] && !cz.marks[cz.cur];
    const left = czOrder().length;
    const ng = Object.values(cz.marks).filter(v => v === 'ng').length;
    if (clozeOf(b).total === 0) btns = `<button class="go" data-tab="answer">다음: 모범답안 →</button>`;
    else if (left && cz.cur >= 0) {
      btns = shown ? `<button class="ngb" data-czv="ng">모름</button><button class="okb" data-czv="ok">앎</button>`
                   : `<button class="go" data-act="czShow">정답 보기 <small>${left}개 남음</small></button>`;
    } else {
      btns = (ng ? `<button class="ghost" data-act="czWrong">틀린 것만 다시 (${ng})</button>` : '') + `<button class="go" data-tab="answer">다음: 모범답안 →</button>`;
    }
  } else if (view.tab === 'answer') {
    btns = `<button class="go" data-act="finish">채점 끝내기</button>`;
  }
  return `<div class="actionbar"><div class="wrap">${btns}</div></div>`;
}
function nextInQueue(curId) {
  const { q } = todayQueue(todayStr());
  return q.find(id => id !== curId) || null;
}

function renderResult(b) {
  const r = view.done;
  const pct = x => x.total ? Math.round(x.ok / x.total * 100) : 100;
  const big = r.mode === 'new' ? '오늘 처음 공부 끝' : r.mode === 'extra' ? '추가 연습 끝' : r.res.pass ? '통과' : '내일 다시';
  const cz = clozeOf(b);
  const wrongKw = Object.entries(view.cz ? view.cz.marks : {}).filter(([, v]) => v !== 'ok').map(([i]) => cz.texts[i]);
  const unmarked = cz.total - Object.keys(view.cz ? view.cz.marks : {}).length;
  const wrongOl = b.outline.filter((o, i) => view.outlineMarks[i] !== 'ok').map(o => o.text);
  const ring = (lab, x) => `<div class="ring"><svg viewBox="0 0 36 36"><circle cx="18" cy="18" r="15.5" class="bg"/><circle cx="18" cy="18" r="15.5" class="fg ${pct(x) >= 80 ? 'pass' : ''}" stroke-dasharray="${pct(x) * 0.974} 100"/></svg><b>${pct(x)}%</b><span>${lab} ${x.ok}/${x.total}</span></div>`;
  return `<div class="result">
    <div class="big">${big}</div>
    <div class="rings">${ring('소제목', r.outline)}${ring('핵심어', r.kw)}</div>
    <div class="next">다음 복습 <b>${r.res.due ? fmt(r.res.due) : '—'}</b></div>
    <p>${esc(r.res.msg)}</p>
    <p class="small">기준: 소제목 · 핵심어 모두 80% 이상이면 통과. 판정하지 않은 빈칸 · 소제목은 틀린 것으로 셉니다${unmarked > 0 ? `(판정 안 한 빈칸 ${unmarked}개)` : ''}.</p></div>
    ${wrongOl.length ? `<div class="section-h">놓친 소제목 ${wrongOl.length}</div><div class="wl">${wrongOl.map(t => `<span class="tagx">${esc(t)}</span>`).join('')}</div>` : ''}
    ${wrongKw.length ? `<div class="section-h">모른 핵심어 ${wrongKw.length} — 오답노트에 저장</div><div class="wl">${wrongKw.slice(0, 60).map(t => `<span class="tagx ng">${esc(t)}</span>`).join('')}</div>` : ''}
    ${b.tips.length ? `<div class="note k-TIP" style="margin:14px 0 0"><span class="tg">TIP 헷갈림</span>${b.tips.map(esc).join('<br>')}</div>` : ''}`;
}
function finish(b) {
  const total = b.outline.length;
  const ok = Object.values(view.outlineMarks).filter(v => v === 'ok').length;
  const cz = czState(b); const ct = clozeOf(b);
  const kwOk = Object.values(cz.marks).filter(v => v === 'ok').length;
  const outline = { ok, total }, kw = { ok: kwOk, total: ct.total };
  // 오답노트 반영: 판정 안 한 빈칸은 오답노트에 넣지 않음(점수만 틀림 처리)
  for (const [i, v] of Object.entries(cz.marks)) noteKw(b.id, i, v);
  b.outline.forEach((o, i) => { if (view.outlineMarks[i]) noteOl(b.id, i, view.outlineMarks[i]); });
  const res = applyResult(b, view.mode, outline, kw);
  view.done = { mode: view.mode, outline, kw, res };
  if (state.sessions[b.id]) state.sessions[b.id].finished = true;
  saveState();
  render(); window.scrollTo(0, 0);
}

/* ---------- 오답 모아 풀기 ---------- */
function startDrill(ids) {
  const queue = [];
  for (const id of ids) {
    const w = state.wrong[id]; if (!w || !byId[id]) continue;
    for (const i of Object.keys(w.kw).map(Number).sort((a, b) => a - b)) if (clozeOf(byId[id]).texts[i]) queue.push({ id, i });
  }
  if (!queue.length) return toast('풀 오답이 없습니다');
  pushView({ name: 'drill', queue, pos: 0, shown: false, res: {} });
}
function renderDrill() {
  const v = view; const total = v.queue.length;
  let body;
  if (v.pos >= total) {
    const ok = Object.values(v.res).filter(x => x === 'ok').length;
    body = `<div class="result"><div class="big">오답 ${total}개 풀기 끝</div>
      <div class="row"><span>이번에 앎 → 오답노트에서 뺌</span><b>${ok}</b></div>
      <div class="row"><span>아직 모름 → 남김</span><b>${total - ok}</b></div></div>`;
  } else {
    const { id, i } = v.queue[v.pos]; const b = byId[id]; const cz = clozeOf(b);
    const it = cz.items[cz.where[i]];
    const fake = { marks: {}, shown: {}, cur: i };
    const allParts = it.t === 'line' ? it.label.concat(it.parts) : it.first.concat(...it.cells.map(c => c.parts));
    allParts.forEach(p => { if (p.blank !== undefined && p.blank !== i) fake.marks[p.blank] = 'plainv'; });
    if (v.shown) fake.shown[i] = true;
    let line = '';
    if (it.t === 'line') line = `<div class="cz-line">${it.label.length ? `<span class="lab">${it.num ? it.num + ' ' : ''}${partsHtml(it.label, fake)}</span>` : ''}${partsHtml(it.parts, fake)}</div>`;
    else line = `<div class="cz-row"><div class="rh">${partsHtml(it.first, fake)}</div>${it.cells.map(c => `<span class="cell"><span class="ch">${esc(c.h)}</span> ${partsHtml(c.parts, fake)}</span>`).join('')}</div>`;
    const miss = (state.wrong[id] && state.wrong[id].kw[i]) ? state.wrong[id].kw[i].n : 1;
    body = `<div class="czbar"><div class="cz-count">${v.pos + 1} / ${total}</div><div class="bar"><i style="width:${v.pos / total * 100}%"></i></div></div>
      <div class="dcard"><div class="dmeta"><b>${esc(id)}</b> ${esc(b.title)} <span class="r">모름 ${miss}회</span></div>
      <div class="dctx">${esc(it.h1 || '')}${it.h2 ? ' › ' + esc(it.h2) : ''}</div>${line}</div>
      <button class="textbtn" data-open="${id}" data-tabgo="answer">이 블록 모범답안 열기</button>`;
  }
  app.innerHTML = `<header class="top"><div class="wrap"><button class="iconbtn" data-act="home" aria-label="뒤로">${icon('back')}</button><h1>오답 핵심어<small>여러 블록 모아 풀기</small></h1></div></header>
    <main class="wrap pad-bottom">${body}</main>
    <div class="actionbar"><div class="wrap">${v.pos >= total ? '<button class="go" data-act="home">돌아가기</button>' : v.shown ? '<button class="ngb" data-dv="ng">모름</button><button class="okb" data-dv="ok">앎</button>' : '<button class="go" data-act="drillShow">정답 보기</button>'}</div></div>`;
}

/* ---------- 실전 답안 연습 ---------- */
let timerId = null, wakeLock = null, resetArm = false;
function stopTimer() {
  if (timerId) { clearInterval(timerId); timerId = null; }
  if (wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
}
async function keepAwake() { try { if ('wakeLock' in navigator && !wakeLock) wakeLock = await navigator.wakeLock.request('screen'); } catch (e) {} }
function startExam(id) {
  const b = byId[id];
  pushView({ name: 'exam', id, phase: 'write', limit: EXAM_MIN[b.kind] * 60, acc: 0, runAt: Date.now(), ol: {}, kw: {} });
}
function examElapsed() { return view.acc + (view.runAt ? (Date.now() - view.runAt) / 1000 : 0); }
function renderExam() {
  const v = view; const b = byId[v.id];
  stopTimer();
  let body = '', bar = '';
  if (v.phase === 'write') {
    const pq = v.practical && b.practical;
    body = `${pq ? `<div class="qbox"><div class="lab">실전형 변형 문제</div><div class="q">${esc(b.practical)}</div><div class="sub">원래 문제 · ${esc(b.question)}</div></div>` : qbox(b)}
      ${b.practical ? `<button class="textbtn" data-act="examVar">${pq ? '원래 문제로 바꾸기' : '실전형 변형 문제로 바꾸기'}</button>` : ''}
      <div class="timer ${examElapsed() > v.limit ? 'over' : ''}"><span id="tleft">${clock(v.limit - examElapsed())}</span><small>${b.kind} 문항 ${EXAM_MIN[b.kind]}분 기준 · ${v.runAt ? '진행 중' : '멈춤'}</small></div>
      ${metaBar(b)}
      <div class="guide">종이나 굿노트에 답안을 씁니다. 앱 화면은 보지 않아도 됩니다. 다 쓰면 「다 썼음 · 채점」.</div>`;
    bar = `<button class="ghost" data-act="examPause">${v.runAt ? '멈춤' : '계속'}</button><button class="go" data-act="examCheck">다 썼음 · 채점</button>`;
  } else if (v.phase === 'check') {
    const ol = b.outline.map((o, i) => `<div class="oline l${o.level}"><span class="txt">${esc(o.text)}</span><span class="mark"><button class="ok ${v.ol[i] === 'ok' ? 'on' : ''}" data-eol="${i}" data-v="ok">○</button><button class="ng ${v.ol[i] === 'ng' ? 'on' : ''}" data-eol="${i}" data-v="ng">×</button></span></div>`).join('');
    const kw = b.keywords.map((t, i) => `<button class="kwchip ${v.kw[i] ? 'on' : ''}" data-ekw="${i}">${esc(plain(t))}</button>`).join('');
    body = `<div class="timer small"><span>${clock(v.sec)}</span><small>사용 시간 (기준 ${EXAM_MIN[b.kind]}분${v.sec > v.limit ? ` · ${Math.ceil((v.sec - v.limit) / 60)}분 초과` : ''})</small></div>
      <div class="section-h">① 목차 — 내 답안에 있으면 ○</div>${ol}
      <div class="section-h">② 핵심어 — 답안에 쓴 것을 누르세요 <span class="r" id="kwcount">${Object.values(v.kw).filter(Boolean).length}/${b.keywords.length}</span></div>
      <div class="kwwrap">${kw}</div>
      <button class="textbtn" data-act="examAns">모범답안 펼쳐 대조하기</button>
      ${v.showAns ? answerHtml(b, 'all') : ''}`;
    bar = `<button class="go" data-act="examSave">채점 저장</button>`;
  } else {
    const e = v.saved; const pc = x => x.total ? Math.round(x.ok / x.total * 100) : 0;
    const miss = b.keywords.filter((t, i) => !v.kw[i]).map(plain);
    body = `<div class="result"><div class="big">실전 연습 기록</div>
      <div class="row"><span>사용 시간</span><b>${clock(e.sec)} / ${EXAM_MIN[b.kind]}:00</b></div>
      <div class="row"><span>목차</span><b>${e.outline.ok}/${e.outline.total} (${pc(e.outline)}%)</b></div>
      <div class="row"><span>핵심어</span><b>${e.kw.ok}/${e.kw.total} (${pc(e.kw)}%)</b></div>
      <p class="small">실전 연습은 복습 일정을 바꾸지 않습니다.</p></div>
      ${miss.length ? `<div class="section-h">답안에 빠진 핵심어 ${miss.length}</div><div class="wl">${miss.map(t => `<span class="tagx ng">${esc(t)}</span>`).join('')}</div>` : ''}`;
    bar = `<button class="ghost" data-act="home">닫기</button><button class="go" data-act="examRand" data-kind="${b.kind}">${b.kind} 한 문제 더</button>`;
  }
  app.innerHTML = `<header class="top"><div class="wrap"><button class="iconbtn" data-act="home" aria-label="뒤로">${icon('back')}</button><h1>${esc(b.id)} · 실전<small>${esc(b.title)}</small></h1></div></header>
    <main class="wrap pad-bottom">${body}</main><div class="actionbar"><div class="wrap">${bar}</div></div>`;
  if (v.phase === 'write' && v.runAt) {
    keepAwake();
    timerId = setInterval(() => {
      const el = document.getElementById('tleft'); if (!el) return stopTimer();
      const left = v.limit - examElapsed(); el.textContent = clock(left);
      el.parentElement.classList.toggle('over', left < 0);
    }, 500);
  }
}

/* ---------- 이벤트 ---------- */
function toast(msg) {
  document.querySelectorAll('.toast').forEach(t => t.remove());
  const t = document.createElement('div'); t.className = 'toast'; t.textContent = msg; document.body.appendChild(t);
  setTimeout(() => t.remove(), 2200);
}
function keepScroll(fn) { const y = window.scrollY; fn(); window.scrollTo(0, y); }
app.addEventListener('click', e => {
  const el = e.target.closest('[data-open],[data-hometab],[data-filter],[data-tab],[data-act],[data-om],[data-blank],[data-czv],[data-dv],[data-drill],[data-set],[data-ans],[data-jump],[data-eol],[data-ekw],[data-exam]');
  if (!el) return;
  const d = el.dataset;
  if (d.open) { if (view.name !== 'home') leaveStudy(); return openBlock(d.open, d.tabgo ? { tab: d.tabgo } : {}); }
  if (d.hometab) { view = { name: 'home', tab: d.hometab, filter: view.filter, q: view.q }; render(); return window.scrollTo(0, 0); }
  if (d.filter) { view.filter = d.filter; return render(); }
  if (d.set) { state.settings[d.set] = d.v; saveState(); return keepScroll(render); }
  if (d.drill) return startDrill([d.drill]);
  if (d.exam) return startExam(d.exam);
  if (d.tab) { if (view.tab === 'outline') saveDraft(); view.tab = d.tab; render(); return window.scrollTo(0, 0); }
  if (d.ans) { view.ansMode = d.ans; return keepScroll(render); }
  if (d.jump !== undefined) { const t = document.getElementById('sec' + d.jump); if (t) window.scrollTo({ top: window.scrollY + t.getBoundingClientRect().top - 130, behavior: 'smooth' }); return; }
  if (d.om !== undefined) { view.outlineMarks[d.om] = d.v; return keepScroll(render); }
  if (d.eol !== undefined) { view.ol[d.eol] = d.v; return keepScroll(render); }
  if (d.ekw !== undefined) { view.kw[d.ekw] = !view.kw[d.ekw]; el.classList.toggle('on'); const r = document.getElementById('kwcount'); if (r) r.textContent = `${Object.values(view.kw).filter(Boolean).length}/${byId[view.id].keywords.length}`; return; }
  if (d.blank !== undefined) {
    if (view.name === 'drill') { if (!view.shown) { view.shown = true; render(); } return; }
    if (view.name !== 'block') return;
    const i = +d.blank; const cz = view.cz;
    if (cz.marks[i]) cz.marks[i] = cz.marks[i] === 'ok' ? 'ng' : 'ok';
    else if (cz.cur === i) cz.shown[i] = true;
    else cz.cur = i;
    return keepScroll(render);
  }
  if (d.czv) {
    const cz = view.cz; if (cz.cur < 0) return;
    cz.marks[cz.cur] = d.czv; czAdvance();
    keepScroll(render); return scrollToCur(true);
  }
  if (d.dv) {
    const { id, i } = view.queue[view.pos];
    view.res[view.pos] = d.dv; noteKw(id, i, d.dv); saveState();
    view.pos++; view.shown = false; render(); return window.scrollTo(0, 0);
  }
  switch (d.act) {
    case 'home': goHome(); break;
    case 'onboarded': state.onboarded = true; saveState(); render(); break;
    case 'showOnboard': state.onboarded = false; saveState(); view = { name: 'home', tab: 'today' }; render(); window.scrollTo(0, 0); break;
    case 'reveal': el.classList.toggle('open'); break;
    case 'hint': saveDraft(); view.hint = true; keepScroll(render); break;
    case 'examVar': view.practical = !view.practical; keepScroll(render); break;
    case 'showOutline': saveDraft(); view.outlineShown = true; autoMarkOutline(byId[view.id]); render(); window.scrollTo(0, 0); break;
    case 'retryOutline': view.outlineShown = false; view.outlineMarks = {}; render(); break;
    case 'olAll': byId[view.id].outline.forEach((o, i) => { if (!view.outlineMarks[i]) view.outlineMarks[i] = 'ok'; }); keepScroll(render); break;
    case 'czShow': { const cz = view.cz; cz.shown[cz.cur] = true; keepScroll(render); break; }
    case 'czWrong': {
      const cz = view.cz; cz.redo = new Set(Object.keys(cz.marks).filter(k => cz.marks[k] === 'ng').map(Number));
      cz.redo.forEach(i => { delete cz.marks[i]; delete cz.shown[i]; });
      view.czOnlyWrong = true; cz.cur = Math.min(...cz.redo); render(); scrollToCur(true); break;
    }
    case 'finish': finish(byId[view.id]); break;
    case 'openNext': leaveStudy(); history.back(); setTimeout(() => openBlock(d.id), 80); break;
    case 'bookmark': { const id = view.id; if (state.bookmarks[id]) delete state.bookmarks[id]; else state.bookmarks[id] = true; saveState(); toast(state.bookmarks[id] ? '북마크에 넣었습니다' : '북마크에서 뺐습니다'); keepScroll(render); break; }
    case 'zoom': el.classList.toggle('big'); break;
    case 'drillAll': startDrill(Object.keys(state.wrong).sort((a, b) => (byId[a] ? byId[a].plan.seq : 999) - (byId[b] ? byId[b].plan.seq : 999))); break;
    case 'drillShow': view.shown = true; render(); break;
    case 'examThis': { const id = view.id; leaveStudy(); view = { name: 'home', tab: homeTab }; startExam(id); break; }
    case 'examRand': {
      const kind = d.kind; let pool = DATA.blocks.filter(b => b.kind === kind && isLearned(b.id));
      if (!pool.length) pool = DATA.blocks.filter(b => b.kind === kind);
      const recent = new Set(state.exams.slice(-5).map(x => x.id));
      const fresh = pool.filter(b => !recent.has(b.id)); if (fresh.length) pool = fresh;
      const b = pool[Math.floor(Math.random() * pool.length)];
      if (view.name === 'exam') { view = { name: 'home', tab: homeTab }; try { history.replaceState({ inner: 1 }, ''); } catch (e) {} go({ name: 'exam', id: b.id, phase: 'write', limit: EXAM_MIN[b.kind] * 60, acc: 0, runAt: Date.now(), ol: {}, kw: {} }); }
      else startExam(b.id);
      break;
    }
    case 'examPause': if (view.runAt) { view.acc += (Date.now() - view.runAt) / 1000; view.runAt = 0; } else view.runAt = Date.now(); render(); break;
    case 'examCheck': view.sec = Math.round(examElapsed()); view.acc = view.sec; view.runAt = 0; view.phase = 'check'; render(); window.scrollTo(0, 0); break;
    case 'examAns': view.showAns = !view.showAns; keepScroll(render); break;
    case 'examSave': {
      const b = byId[view.id];
      const e = { id: b.id, date: todayStr(), at: Date.now(), sec: view.sec, outline: { ok: Object.values(view.ol).filter(x => x === 'ok').length, total: b.outline.length }, kw: { ok: Object.values(view.kw).filter(Boolean).length, total: b.keywords.length }, ...(view.practical && b.practical ? { variant: 1 } : {}) };
      state.exams.push(e); saveState(); view.saved = e; view.phase = 'done'; render(); window.scrollTo(0, 0); break;
    }
    case 'export': doExport(); break;
    case 'import': document.getElementById('importFile').click(); break;
    case 'reset':
      if (!resetArm) { resetArm = true; keepScroll(render); setTimeout(() => { resetArm = false; if (view.name === 'home' && view.tab === 'me') keepScroll(render); }, 5000); break; }
      resetArm = false;
      { const s = state.settings; const old = Object.keys(SYNC.last); state = blankState(); state.settings = s; state.onboarded = true;
        if (SYNC.col) old.filter(id => id !== 'meta').forEach(id => { SYNC.col.doc(id).delete().catch(() => {}); delete SYNC.last[id]; });
        PREV = null; saveState(); flushSync(true); toast('기록을 모두 지웠습니다'); keepScroll(render); }
      break;
  }
});
function saveDraft() { const ta = document.getElementById('outlineInput'); if (ta) view.outlineDraft = ta.value; }
app.addEventListener('change', async e => {
  if (e.target.id !== 'importFile') return;
  const f = e.target.files[0]; if (!f) return;
  try {
    const j = JSON.parse(await f.text());
    if (j.app !== 'pe141' || !j.state || !j.state.progress) throw new Error('이 앱의 백업 파일이 아닙니다');
    const n = mergeState(j.state); toast(`${n}개 블록 기록을 합쳤습니다`); render();
  } catch (err) { toast('가져오기 실패: ' + err.message); }
  e.target.value = '';
});
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') { if (view.name === 'block' && !view.done) saveSession(); saveState(); flushSync(true); } });

/* ---------- 시작 ---------- */
(async function init() {
  applySettings();
  try {
    const r = await fetch('data/blocks.json');
    DATA = await r.json();
  } catch (e) {
    app.innerHTML = '<p class="loading">자료를 불러오지 못했습니다. 처음 한 번은 인터넷이 연결된 상태로 여세요.</p>'; return;
  }
  for (const b of DATA.blocks) {
    byId[b.id] = b;
    SEARCH[b.id] = [b.id, b.title, b.question, b.keywords.map(plain).join(' '), b.outline.map(o => o.text).join(' '),
      b.body.map(n => plain((n.label || '') + ' ' + (n.text ? (Array.isArray(n.text) ? n.text.join(' ') : n.text) : '') + ' ' + (n.rows ? n.rows.flat().join(' ') : ''))).join(' ')].join(' ').replace(/\s+/g, ' ').toLowerCase();
    SNIP[b.id] = (b.question + ' ' + b.body.map(n => plain((n.label || '') + ' ' + (typeof n.text === 'string' ? n.text : '') + ' ' + (n.rows ? n.rows.flat().join(' ') : ''))).join(' ')).replace(/\s+/g, ' ').toLowerCase();
    const d = b.plan.date;
    if (!SLOTS.length || SLOTS[SLOTS.length - 1].date !== d) SLOTS.push({ date: d, ids: [] });
    SLOTS[SLOTS.length - 1].ids.push(b.id);
  }
  PREV = docsOf(state);
  try { history.replaceState({}, ''); } catch (e) {}
  render();
  syncStart();
  if ('serviceWorker' in navigator && location.protocol !== 'file:' && !window.claude && !/claudeusercontent\.com$/.test(location.hostname)) navigator.serviceWorker.register('sw.js').catch(() => {});
})();
