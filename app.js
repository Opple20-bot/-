/* 141회 도시계획기술사 암기 — 오프라인 PWA (프레임워크 없음) */
'use strict';

const STORE_KEY = 'pe141.v1';
const EXAM = '2027-01-30';
const REST_UNTIL = '2027-01-18'; // 6주 2회전 시작일: 1·3·7일 복습을 모두 통과한 블록은 이날까지 쉼
const INTERVALS = [1, 2, 4];     // 학습일 기준 1·3·7일 = 단계별 간격 1→2→4일
const PASS = 0.8;                // 소제목·핵심어 각각 80% 이상이면 「맞음」
const WEEK_RANGES = [
  ['2026-12-14', '2026-12-20'], ['2026-12-21', '2026-12-27'], ['2026-12-28', '2027-01-03'],
  ['2027-01-04', '2027-01-10'], ['2027-01-11', '2027-01-17'], ['2027-01-18', '2027-01-24'], ['2027-01-25', '2027-01-30']];
const WEEK_NOTE = ['★★★ 13블록', '★★★ 7블록 + 복습', '★★★ 12블록', '★★★ 16블록', '★★ 51블록 목차 + N26', '★★★ 2회전 · ★★ 목차 2회', '틀린 블록 · 1단계 5블록'];

/* ---------- 날짜 ---------- */
const pad = n => String(n).padStart(2, '0');
function todayStr() {
  const q = new URLSearchParams(location.search).get('today');
  if (q && /^\d{4}-\d{2}-\d{2}$/.test(q)) return q;
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
function toDate(s) { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); }
function addDays(s, n) { const d = toDate(s); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; }
function diffDays(a, b) { return Math.round((toDate(b) - toDate(a)) / 86400000); }
const WD = ['일', '월', '화', '수', '목', '금', '토'];
function fmt(s) { const d = toDate(s); return `${d.getMonth() + 1}.${d.getDate()}.(${WD[d.getDay()]})`; }

/* ---------- 저장 ---------- */
function loadState() {
  try { const s = JSON.parse(localStorage.getItem(STORE_KEY)); if (s && s.progress) return s; } catch (e) {}
  return { version: 1, progress: {}, lastBackup: null, created: todayStr() };
}
function saveState() {
  state.updated = new Date().toISOString();
  localStorage.setItem(STORE_KEY, JSON.stringify(state));
}
let state = loadState();
let DATA = null;
const byId = {};

/* ---------- 텍스트 ---------- */
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function rich(s) {
  return esc(s).replace(/==(.+?)==/g, '<mark>$1</mark>').replace(/〔(.+?)〕/g, '<span class="itag">$1</span>');
}
const plain = s => String(s ?? '').replace(/==/g, '').replace(/〔(.+?)〕/g, '$1');

/* ---------- 일정 ---------- */
function prog(id) { return state.progress[id] || null; }
function isLearned(id) { const p = prog(id); return !!(p && p.learnedOn); }
function nextNew(today) {
  // 일정 순서에서 아직 안 한 블록이 있는 첫 날짜(오늘 이전) 묶음 → 오늘 새로 할 블록
  const blocks = DATA.blocks;
  const slots = [];
  for (const b of blocks) {
    const d = b.plan.date;
    if (!slots.length || slots[slots.length - 1].date !== d) slots.push({ date: d, ids: [] });
    slots[slots.length - 1].ids.push(b.id);
  }
  const open = slots.filter(s => s.ids.some(id => !isLearned(id)));
  const due = open.filter(s => s.date <= today);
  const cur = due[0] || null;
  const doneToday = blocks.filter(b => prog(b.id) && prog(b.id).learnedOn === today).map(b => b.id);
  const ahead = !cur ? (open[0] || null) : null;
  return { cur, lateBy: cur ? diffDays(cur.date, today) : 0, ahead, doneToday, backlogSlots: due.length };
}
function dueReviews(today) {
  return DATA.blocks.filter(b => { const p = prog(b.id); return p && p.learnedOn && p.due && p.due <= today; })
    .sort((a, b) => (prog(a.id).due.localeCompare(prog(b.id).due)) || a.plan.seq - b.plan.seq);
}
function weekIndex(today) {
  for (let i = 0; i < WEEK_RANGES.length; i++) if (today >= WEEK_RANGES[i][0] && today <= WEEK_RANGES[i][1]) return i;
  return today < WEEK_RANGES[0][0] ? 0 : WEEK_RANGES.length - 1;
}
function statusChip(b, today) {
  const p = prog(b.id);
  if (b.pending) return '<span class="chip">준비 중</span>';
  if (!p || !p.learnedOn) return b.plan.date < today ? '<span class="chip late">밀림</span>' : '<span class="chip">' + fmt(b.plan.date) + '</span>';
  if (p.due && p.due <= today) return '<span class="chip due">복습</span>';
  if (p.stage >= 3) return '<span class="chip done">1·3·7 끝</span>';
  return `<span class="chip done">복습 ${fmt(p.due)}</span>`;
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
    msg = '복습일 전 추가 연습이라 일정은 그대로입니다.';
  }
  p.history.push({ date: today, mode, outline, kw, pass });
  saveState();
  return { pass, msg, due: p.due, stage: p.stage };
}

/* ---------- 라우팅 ---------- */
const app = document.getElementById('app');
let view = { name: 'home', tab: 'today' };
function go(v) { view = v; render(); window.scrollTo(0, 0); }
window.addEventListener('popstate', () => { if (view.name !== 'home') { view = { name: 'home', tab: view.homeTab || 'today' }; render(); } });
function pushBlock(v) { history.pushState({}, ''); go(v); }

function render() {
  if (!DATA) return;
  if (view.name === 'home') return renderHome();
  if (view.name === 'block') return renderBlock();
}

/* ---------- 홈 ---------- */
function renderHome() {
  const today = todayStr();
  const dleft = diffDays(today, EXAM);
  const learned = DATA.blocks.filter(b => isLearned(b.id)).length;
  const wi = weekIndex(today);
  const [ws, we] = WEEK_RANGES[wi];
  const weekBlocks = DATA.blocks.filter(b => b.plan.date >= ws && b.plan.date <= we);
  const weekDone = weekBlocks.filter(b => isLearned(b.id)).length;
  const nn = nextNew(today);
  const rv = dueReviews(today);
  const tab = view.tab || 'today';

  let first = null, firstLabel = '';
  const newIds = nn.cur ? nn.cur.ids.filter(id => !isLearned(id)) : [];
  // 일정이 밀린 날은 복습 먼저(일정표 규칙 ①), 아니면 새 블록 먼저
  const rvFirst = rv.length && (nn.lateBy > 0 || !newIds.length);
  if (rvFirst) { first = rv[0]; firstLabel = '복습'; }
  else if (newIds.length) { first = byId[newIds[0]]; firstLabel = '새로 외우기'; }

  let body = '';
  if (tab === 'today') {
    body += `<div class="hero"><div class="date">${fmt(today)} · ${wi + 1}주차 · 목표 ${WEEK_NOTE[wi]}</div></div>`;
    if (first) {
      body += `<button class="primary" data-open="${first.id}"><small>${firstLabel} · ${first.kind} ${first.points}점${rvFirst && nn.lateBy > 0 ? ' · 밀린 날은 복습 먼저' : ''}</small>${esc(first.id)} ${esc(first.title)} 시작</button>`;
    } else {
      body += `<div class="primary" style="background:var(--bg2);color:var(--ink)"><small>오늘</small>오늘 할 일을 다 했습니다</div>`;
    }
    body += `<div class="stats">
        <div class="stat"><b>${rv.length + newIds.length}</b><span>오늘 남은 블록</span></div>
        <div class="stat"><b>${learned}<small style="font-size:.8rem;color:var(--ink3)">/100</small></b><span>끝낸 블록</span><div class="bar"><i style="width:${learned}%"></i></div></div>
        <div class="stat"><b>${weekDone}<small style="font-size:.8rem;color:var(--ink3)">/${weekBlocks.length}</small></b><span>이번 주 목표</span><div class="bar"><i style="width:${weekBlocks.length ? weekDone / weekBlocks.length * 100 : 0}%"></i></div></div>
      </div>`;
    body += `<div class="section-h">오늘 새로 외울 블록${nn.cur ? ` · 일정 ${fmt(nn.cur.date)}` : ''}</div>`;
    if (nn.cur && nn.lateBy > 0) body += `<div class="note-line">일정보다 ${nn.lateBy}일 늦었습니다. 건너뛰지 않고 이 순서대로 이어 갑니다.</div>`;
    if (nn.cur) {
      body += '<div class="list">' + nn.cur.ids.map(id => itemRow(byId[id], today)).join('') + '</div>';
    } else {
      const doneT = nn.doneToday.map(id => itemRow(byId[id], today)).join('');
      body += doneT ? `<div class="list">${doneT}</div>` : '';
      body += `<div class="empty">오늘 새로 외울 블록은 없습니다${nn.ahead ? ' — 복습에 집중하는 날입니다' : ''}.</div>`;
      if (nn.ahead) body += `<button class="secondary" data-open="${nn.ahead.ids.find(id => !isLearned(id))}">다음 블록 미리 하기 (${fmt(nn.ahead.date)} 예정분)</button>`;
    }
    body += `<div class="section-h">오늘 복습 · 1·3·7일 (${rv.length})</div>`;
    body += rv.length ? '<div class="list">' + rv.map(b => itemRow(b, today, true)).join('') + '</div>' : '<div class="empty">오늘 복습할 블록이 없습니다.</div>';
    body += `<p class="note-line" style="margin-top:18px">복습은 미루지 마세요. 일정이 밀리면 새 블록을 미루고 복습을 지킵니다(공부 일정표 규칙 ①).</p>`;
  } else if (tab === 'all') {
    const f = view.filter || 'all';
    const list = DATA.blocks.filter(b => f === 'all' ? true : f === '3' ? b.stars === 3 : f === '2' ? b.stars === 2 : f === 'todo' ? !isLearned(b.id) : isLearned(b.id));
    body += `<div class="filter">${[['all', '전체'], ['3', '★★★ 49'], ['2', '★★ 51'], ['todo', '안 한 것'], ['done', '한 것']].map(([k, t]) => `<button data-filter="${k}" class="${f === k ? 'on' : ''}">${t}</button>`).join('')}</div>`;
    body += '<div class="list">' + list.map(b => itemRow(b, today)).join('') + '</div>';
    body += '<p class="note-line">★★ 51블록의 날짜(1.11.~1.17.)는 일정표에 순서만 있어 하루 7~8블록으로 나눈 값입니다.</p>';
  } else {
    body += renderBackup();
  }

  app.innerHTML = `
  <header class="top"><div class="wrap"><h1>141회 암기</h1><span class="dday">D-${dleft}</span></div></header>
  <main class="wrap pad-bottom">
    <div class="tabs-home">
      <button data-hometab="today" class="${tab === 'today' ? 'on' : ''}">오늘</button>
      <button data-hometab="all" class="${tab === 'all' ? 'on' : ''}">전체 100</button>
      <button data-hometab="backup" class="${tab === 'backup' ? 'on' : ''}">기록 백업</button>
    </div>
    ${body}
  </main>`;
}
function itemRow(b, today, review) {
  const p = prog(b.id);
  let sub = `${b.kind} ${b.points}점 · ${'★'.repeat(b.stars)}`;
  if (review && p) sub += ` · ${p.stage + 1}번째 복습${p.due < today ? ` (${fmt(p.due)}부터 밀림)` : ''}`;
  return `<button class="item" data-open="${b.id}"><span class="id">${esc(b.id)}</span><span class="t">${esc(b.title)}<small>${sub}</small></span>${statusChip(b, today)}</button>`;
}

/* ---------- 백업 ---------- */
function renderBackup() {
  const lb = state.lastBackup ? fmt(state.lastBackup.slice(0, 10)) : '아직 없음';
  const n = Object.values(state.progress).filter(p => p.learnedOn).length;
  return `
  <div class="card"><h3>기록 내보내기</h3>
    <p>이 기기에만 저장된 공부 기록(${n}블록)을 파일 하나로 저장합니다. 휴대폰을 바꾸거나 브라우저 기록을 지우기 전에 꼭 내보내 두세요.</p>
    <p class="small">마지막 백업: ${lb}</p>
    <button class="secondary" data-act="export">백업 파일 내보내기</button></div>
  <div class="card"><h3>기록 가져오기 · 다른 기기와 잇기</h3>
    <p>다른 기기에서 내보낸 파일을 고르면 블록마다 더 최근에 공부한 쪽 기록으로 합칩니다. 폰 → 카카오톡 「나에게 보내기」·파일 앱 → PC(또는 아이패드)에서 가져오기 순서로 쓰면 됩니다.</p>
    <button class="secondary" data-act="import">백업 파일 가져오기</button>
    <input type="file" id="importFile" accept="application/json,.json" hidden></div>
  <div class="card"><h3>자료 기준</h3>
    <p class="small">${esc(DATA.source)}. 법령·수치는 통합본 문구를 그대로 옮겼고, 「확인 필요」 표시도 원문 그대로입니다.</p></div>
  <div class="card"><h3>처음부터 다시</h3><p class="small">모든 공부 기록을 지웁니다. 되돌릴 수 없습니다.</p>
    <button class="secondary" data-act="reset" style="color:var(--ng);border-color:#e3b6b2">기록 모두 지우기</button></div>`;
}
async function doExport() {
  const name = `141회_암기기록_${todayStr().replace(/-/g, '')}.json`;
  const blob = new Blob([JSON.stringify({ app: 'pe141', exported: new Date().toISOString(), state }, null, 1)], { type: 'application/json' });
  const file = new File([blob], name, { type: 'application/json' });
  try {
    if (navigator.canShare && navigator.canShare({ files: [file] })) { await navigator.share({ files: [file], title: name }); }
    else { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove(); }
    state.lastBackup = new Date().toISOString(); saveState(); toast('백업 파일을 만들었습니다'); render();
  } catch (e) { if (e.name !== 'AbortError') toast('내보내기 실패: ' + e.message); }
}
function mergeState(inc) {
  let changed = 0;
  for (const [id, p] of Object.entries(inc.progress || {})) {
    const cur = state.progress[id];
    const last = x => (x && x.history && x.history.length ? x.history[x.history.length - 1].date : '');
    if (!cur || last(p) > last(cur) || (last(p) === last(cur) && (p.history || []).length > (cur.history || []).length)) { state.progress[id] = p; changed++; }
  }
  saveState();
  return changed;
}

/* ---------- 블록 화면 ---------- */
const TABS = [['story', '큰 맥락', '이야기 해설'], ['outline', '소제목', '떠올리기'], ['cloze', '핵심어', '빈칸'], ['answer', '모범답안', '보기']];
function openBlock(id) {
  const b = byId[id];
  const today = todayStr();
  const p = prog(id);
  const mode = !p || !p.learnedOn ? 'new' : (p.due && p.due <= today ? 'review' : 'extra');
  pushBlock({ name: 'block', id, mode, tab: mode === 'review' ? 'outline' : 'story', outlineDraft: '', outlineShown: false, outlineMarks: {}, cz: null, czOnlyWrong: false, done: null, homeTab: view.tab });
}
function renderBlock() {
  const b = byId[view.id];
  const modeTxt = { new: '새로 외우기', review: '복습', extra: '추가 연습' }[view.mode];
  let content = '';
  if (b.pending) content = `<div class="pending">이 블록 내용은 3단계(100블록 전체 반영)에서 들어갑니다. 지금은 샘플 N17 · N29만 담겨 있습니다.</div>`;
  else if (view.done) content = renderResult(b);
  else if (view.tab === 'story') content = renderStory(b);
  else if (view.tab === 'outline') content = renderOutline(b);
  else if (view.tab === 'cloze') content = renderCloze(b);
  else content = renderAnswer(b);

  const tabs = TABS.map(([k, a, c], i) => `<button data-tab="${k}" class="${view.tab === k && !view.done ? 'on' : ''}"><b>${i + 1} ${a}</b>${c}</button>`).join('');
  app.innerHTML = `
  <header class="top"><div class="wrap"><button class="iconbtn" data-act="home">‹ 오늘</button><h1>${esc(b.id)} · ${modeTxt}</h1><span class="small">${b.kind} ${b.points}점</span></div></header>
  ${b.pending ? '' : `<nav class="steps"><div class="wrap">${tabs}</div></nav>`}
  <main class="wrap pad-bottom">
    <div class="bhead"><div class="meta">${'★'.repeat(b.stars)} · ${esc(b.trigger || '')}</div><h2>${esc(b.title)}</h2></div>
    ${content}
  </main>
  ${b.pending ? '' : actionBar(b)}`;
  if (view.tab === 'outline' && !view.outlineShown && !view.done) {
    const ta = document.getElementById('outlineInput');
    if (ta) ta.addEventListener('input', e => { view.outlineDraft = e.target.value; });
  }
  if (view.tab === 'cloze' && !view.done) scrollToCur(false);
}
function qbox(b, sub) {
  return `<div class="qbox"><div class="lab">문제</div><div class="q">${esc(b.question)}</div>${sub ? `<div class="sub">${sub}</div>` : ''}</div>`;
}
function renderStory(b) {
  const s = b.story;
  const steps = s.steps.map((st, i) => `
    <h3><span class="n">${'①②③④'[i]}</span>${esc(st.title)}<span class="part">${esc(st.part)}</span></h3>
    ${st.hook ? `<div class="hook">${esc(st.hook)}</div>` : ''}
    ${st.lines.some(l => l.startsWith('·')) ? '<ul>' + st.lines.map(l => `<li>${esc(l)}</li>`).join('') + '</ul>' : st.lines.map(l => `<p>${esc(l)}</p>`).join('')}`).join('');
  return `<div class="story">
    ${qbox(b, b.parent ? '상위 논술 ' + esc(b.parent) : '')}
    <div class="core">${esc(s.core)}</div>
    <h3>비유</h3><p>${esc(s.analogy)}</p>
    ${steps}
    <h3>확인 질문</h3>
    <button class="reveal" data-act="reveal"><div>${esc(s.quiz.q)}</div><div class="hint">눌러서 답 보기</div><div class="a">${esc(s.quiz.a)}</div></button>
    <p class="small">이해용 해설 — 답안 아님(공부 순서판 원문)</p></div>`;
}
function renderOutline(b) {
  if (!view.outlineShown) {
    return `${qbox(b)}
      <div class="guide">책을 덮었다고 생각하고, 문제만 보고 목차(소제목)를 적어 보세요. 몰라도 적습니다. 다 적으면 아래 「정답 대조」를 누르세요.</div>
      <textarea id="outlineInput" placeholder="예) 1. 개요&#10;1) …&#10;2) …&#10;2. 주요내용&#10;…">${esc(view.outlineDraft)}</textarea>`;
  }
  const rows = b.outline.map((o, i) => {
    const m = view.outlineMarks[i];
    return `<div class="oline l${o.level}"><span class="txt">${esc(o.text)}</span>
      <span class="mark"><button class="ok ${m === 'ok' ? 'on' : ''}" data-om="${i}" data-v="ok" aria-label="맞음">○</button><button class="ng ${m === 'ng' ? 'on' : ''}" data-om="${i}" data-v="ng" aria-label="틀림">×</button></span></div>`;
  }).join('');
  const marked = Object.keys(view.outlineMarks).length;
  return `<div class="guide">소제목마다 ○(맞음) · ×(틀림)를 누르세요. 미리 ○가 된 것은 내가 쓴 글과 낱말이 겹친 항목이니 확인만 하면 됩니다. (${marked}/${b.outline.length})</div>
    ${rows}
    ${view.outlineDraft.trim() ? `<div class="small" style="margin-top:14px">내가 적은 것</div><div class="mine">${esc(view.outlineDraft)}</div>` : ''}`;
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

/* 빈칸: 본문 순서대로 형광 구절을 빈칸으로 */
function buildCloze(b) {
  const items = []; // {sec, kind, html parts}
  let k = 0;
  const seg = (t) => {
    const parts = [];
    String(t).split(/(==.+?==)/).forEach(p => {
      if (/^==.+==$/.test(p)) parts.push({ blank: k++, text: p.slice(2, -2) });
      else if (p) parts.push({ text: plain(p) });
    });
    return parts;
  };
  let h1 = '', h2 = '';
  for (const n of b.body) {
    if (n.t === 'h1') { h1 = n.text; h2 = ''; items.push({ t: 'h1', text: n.text }); continue; }
    if (n.t === 'h2') { h2 = n.text; items.push({ t: 'h2', text: n.text }); continue; }
    if ((n.t === 'b' || n.t === 'n') && /==/.test(n.text + n.label)) {
      items.push({ t: 'line', num: n.num || '', label: seg(n.label || ''), parts: seg(n.text) });
    } else if (n.t === 'table' && n.rows.slice(1).some(r => r.some(c => /==/.test(c)))) {
      const head = n.rows[0];
      for (const r of n.rows.slice(1)) {
        if (!r.some(c => /==/.test(c))) continue;
        items.push({ t: 'row', head: r[0], cells: r.slice(1).map((c, i) => ({ h: head[i + 1] || '', parts: seg(c) })), first: seg(r[0]) });
      }
    }
  }
  // 빈칸이 없는 소제목(2단계 제목)은 생략
  const out = items.filter((it, i) => {
    if (it.t !== 'h2') return true;
    const nx = items.slice(i + 1).find(x => x.t !== 'h2' || true);
    return nx && (nx.t === 'line' || nx.t === 'row');
  });
  return { items: out, total: k };
}
function czState(b) {
  if (!view.cz) {
    const built = buildCloze(b);
    view.cz = { built, marks: {}, shown: {}, cur: 0 };
  }
  return view.cz;
}
function blankHtml(p, cz) {
  const st = cz.marks[p.blank] || (cz.shown[p.blank] ? 'shown' : '');
  const hidden = !st;
  const txt = esc(p.text);
  const cls = `blank ${st} ${cz.cur === p.blank ? 'cur' : ''}`;
  return `<span role="button" tabindex="0" class="${cls}" data-blank="${p.blank}" aria-label="${hidden ? '빈칸' : txt}">${txt}</span>`;
}
function partsHtml(parts, cz) { return parts.map(p => p.blank !== undefined ? blankHtml(p, cz) : esc(p.text)).join(''); }
function renderCloze(b) {
  const cz = czState(b);
  const total = cz.built.total;
  if (!total) return '<div class="pending">이 블록에는 형광 핵심어가 없습니다.</div>';
  const ok = Object.values(cz.marks).filter(v => v === 'ok').length;
  const ng = Object.values(cz.marks).filter(v => v === 'ng').length;
  const only = view.czOnlyWrong;
  const hasNg = (parts) => parts.some(p => p.blank !== undefined && (cz.marks[p.blank] === 'ng' || (only && cz.redo && cz.redo.has(p.blank))));
  let html = `<div class="guide">빈칸에 들어갈 핵심어(형광)를 떠올린 뒤 아래 「정답 보기」 → 알았으면 <b style="color:var(--ok)">앎</b>, 몰랐으면 <b style="color:var(--ng)">모름</b>. 빈칸을 직접 눌러 골라도 됩니다.</div>
    <div class="cz-count">앎 <b class="ok">${ok}</b> · 모름 <b class="ng">${ng}</b> · 남음 ${total - ok - ng} / ${total}${only ? ' · 틀린 것만 다시 보는 중' : ''}</div>`;
  for (const it of cz.built.items) {
    if (it.t === 'h1') { html += `<div class="cz-sec">${esc(it.text)}</div>`; continue; }
    if (it.t === 'h2') { html += `<div class="cz-sec l2">${esc(it.text)}</div>`; continue; }
    if (it.t === 'line') {
      const all = it.label.concat(it.parts);
      const dim = only && !hasNg(all);
      const lab = it.label.length ? `<span class="lab">${it.num ? it.num + ' ' : ''}${partsHtml(it.label, cz)}</span>` : (it.num ? `<span class="lab">${it.num}</span>` : '');
      html += `<div class="cz-line ${dim ? 'dim' : ''}">${lab}${partsHtml(it.parts, cz)}</div>`;
    } else if (it.t === 'row') {
      const all = it.first.concat(...it.cells.map(c => c.parts));
      const dim = only && !hasNg(all);
      html += `<div class="cz-row ${dim ? 'dim' : ''}"><div class="rh">${partsHtml(it.first, cz)}</div>${it.cells.map(c => `<span class="cell"><span class="ch">${esc(c.h)}</span> ${partsHtml(c.parts, cz)}</span>`).join('')}</div>`;
    }
  }
  return html;
}
function czOrder() {
  const cz = view.cz; const arr = [];
  for (let i = 0; i < cz.built.total; i++) {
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
  if (r.top < 120 || r.bottom > window.innerHeight - 110) window.scrollTo({ top: window.scrollY + r.top - window.innerHeight * 0.35, behavior: smooth ? 'smooth' : 'auto' });
}

function renderAnswer(b) {
  let h = qbox(b, b.practical ? '실전형 ' + esc(b.practical) : '');
  if (b.answerMeta) h += `<div class="answermeta">${esc(b.answerMeta)}</div>`;
  h += '<div class="ans">';
  for (const n of b.body) {
    if (n.t === 'h1') h += `<h3 class="h1">${esc(n.text)}</h3>`;
    else if (n.t === 'h2') h += `<h4 class="h2">${esc(n.text)}</h4>`;
    else if (n.t === 'b') h += `<div class="b">${n.label ? `<span class="lab">${rich(n.label)}</span>` : ''}${rich(n.text)}</div>`;
    else if (n.t === 'n') h += `<div class="n"><span class="lab">${n.num} ${rich(n.label)}</span>${rich(n.text)}</div>`;
    else if (n.t === 'note') h += `<div class="note k-${n.kind}"><span class="tg">${esc(n.tag)}</span>${n.sub ? `<span class="itag">${esc(n.sub)}</span>` : ''}${rich(n.text)}</div>`;
    else if (n.t === 'table') h += `<div class="tbl"><table><thead><tr>${n.rows[0].map(c => `<th>${rich(c)}</th>`).join('')}</tr></thead><tbody>${n.rows.slice(1).map(r => `<tr>${r.map(c => `<td>${rich(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
    else if (n.t === 'fig') h += `<div class="fig" data-act="zoom"><img src="data/img/${esc(n.img)}" alt="${esc((n.caption || '도식') + ': ' + n.text.map(plain).join(' / '))}" loading="lazy"><div class="zoom">눌러서 크게 보기</div></div>`;
  }
  h += '</div><p class="small">형광 = 득점 핵심어(파란 바탕). 답안지에는 본문 줄만 씁니다 — 참고 · 풀이 · TIP 줄은 이해용.</p>';
  return h;
}

/* ---------- 하단 버튼 ---------- */
function actionBar(b) {
  let btns = '';
  if (view.done) btns = `<button class="go" data-act="home">오늘 화면으로</button>`;
  else if (view.tab === 'story') btns = `<button class="go" data-tab="outline">다음: 소제목 떠올리기 →</button>`;
  else if (view.tab === 'outline') {
    if (!view.outlineShown) btns = `<button class="go" data-act="showOutline">정답 대조</button>`;
    else btns = `<button class="ghost" data-act="retryOutline">다시 쓰기</button><button class="go" data-tab="cloze">다음: 핵심어 빈칸 →</button>`;
  } else if (view.tab === 'cloze') {
    const cz = czState(b);
    const shown = cz.cur >= 0 && cz.shown[cz.cur] && !cz.marks[cz.cur];
    const left = czOrder().length;
    const ng = Object.values(cz.marks).filter(v => v === 'ng').length;
    if (cz.built.total === 0) btns = `<button class="go" data-tab="answer">다음: 모범답안 →</button>`;
    else if (left && cz.cur >= 0) {
      btns = shown ? `<button class="ngb" data-czv="ng">모름</button><button class="okb" data-czv="ok">앎</button>`
                   : `<button class="go" data-act="czShow">정답 보기</button>`;
    } else {
      btns = (ng ? `<button class="ghost" data-act="czWrong">틀린 것만 다시 (${ng})</button>` : '') + `<button class="go" data-tab="answer">다음: 모범답안 →</button>`;
    }
  } else if (view.tab === 'answer') {
    btns = `<button class="go" data-act="finish">채점 끝내기</button>`;
  }
  return `<div class="actionbar"><div class="wrap">${btns}</div></div>`;
}

function renderResult(b) {
  const r = view.done;
  const pct = x => x.total ? Math.round(x.ok / x.total * 100) + '%' : '—';
  return `<div class="result">
    <div class="big">${r.mode === 'new' ? '오늘 처음 공부 끝' : r.res.pass ? '맞음' : '다시 보기'}</div>
    <div class="row"><span>소제목</span><b>${r.outline.ok}/${r.outline.total} (${pct(r.outline)})</b></div>
    <div class="row"><span>핵심어</span><b>${r.kw.ok}/${r.kw.total} (${pct(r.kw)})</b></div>
    <p class="small">기준: 소제목 · 핵심어 모두 80% 이상이면 「맞음」. 판정하지 않은 빈칸 · 소제목은 틀린 것으로 셉니다.</p>
    <div class="next">다음 복습: <b>${r.res.due ? fmt(r.res.due) : '—'}</b></div>
    <p>${esc(r.res.msg)}</p></div>
    ${b.tips.length ? `<div class="note k-TIP" style="margin-left:0"><span class="tg">TIP 헷갈림</span>${b.tips.map(esc).join('<br>')}</div>` : ''}`;
}

function finish(b) {
  const total = b.outline.length;
  const ok = Object.values(view.outlineMarks).filter(v => v === 'ok').length;
  const cz = czState(b);
  const kwOk = Object.values(cz.marks).filter(v => v === 'ok').length;
  const outline = { ok, total }, kw = { ok: kwOk, total: cz.built.total };
  const res = applyResult(b, view.mode, outline, kw);
  view.done = { mode: view.mode, outline, kw, res };
  render(); window.scrollTo(0, 0);
}

/* ---------- 이벤트 ---------- */
function toast(msg) {
  const t = document.createElement('div'); t.className = 'toast'; t.textContent = msg; document.body.appendChild(t);
  setTimeout(() => t.remove(), 2200);
}
app.addEventListener('click', e => {
  const el = e.target.closest('[data-open],[data-hometab],[data-filter],[data-tab],[data-act],[data-om],[data-blank],[data-czv]');
  if (!el) return;
  const d = el.dataset;
  if (d.open) return openBlock(d.open);
  if (d.hometab) { view = { name: 'home', tab: d.hometab }; return render(); }
  if (d.filter) { view.filter = d.filter; return render(); }
  if (d.tab) { if (view.tab === 'outline') saveDraft(); view.tab = d.tab; render(); return window.scrollTo(0, 0); }
  if (d.om !== undefined) { view.outlineMarks[d.om] = d.v; const y = window.scrollY; render(); return window.scrollTo(0, y); }
  if (d.blank !== undefined) {
    const i = +d.blank; const cz = view.cz;
    if (cz.marks[i]) { cz.marks[i] = cz.marks[i] === 'ok' ? 'ng' : 'ok'; }
    else if (cz.cur === i) { cz.shown[i] = true; }
    else { cz.cur = i; }
    const y = window.scrollY; render(); return window.scrollTo(0, y);
  }
  if (d.czv) {
    const cz = view.cz; if (cz.cur < 0) return;
    cz.marks[cz.cur] = d.czv; czAdvance();
    const y = window.scrollY; render(); window.scrollTo(0, y); return scrollToCur(true);
  }
  switch (d.act) {
    case 'home': history.back(); setTimeout(() => { if (view.name !== 'home') { view = { name: 'home', tab: 'today' }; render(); } }, 60); break;
    case 'reveal': el.classList.toggle('open'); break;
    case 'showOutline': saveDraft(); view.outlineShown = true; autoMarkOutline(byId[view.id]); render(); window.scrollTo(0, 0); break;
    case 'retryOutline': view.outlineShown = false; view.outlineMarks = {}; render(); break;
    case 'czShow': { const cz = view.cz; cz.shown[cz.cur] = true; const y = window.scrollY; render(); window.scrollTo(0, y); break; }
    case 'czWrong': {
      const cz = view.cz; cz.redo = new Set(Object.keys(cz.marks).filter(k => cz.marks[k] === 'ng').map(Number));
      cz.redo.forEach(i => { delete cz.marks[i]; delete cz.shown[i]; });
      view.czOnlyWrong = true; cz.cur = Math.min(...cz.redo); render(); scrollToCur(true); break;
    }
    case 'finish': finish(byId[view.id]); break;
    case 'zoom': el.classList.toggle('big'); break;
    case 'export': doExport(); break;
    case 'import': document.getElementById('importFile').click(); break;
    case 'reset':
      if (confirm('모든 공부 기록을 지울까요? 되돌릴 수 없습니다.')) { state = { version: 1, progress: {}, lastBackup: null, created: todayStr() }; saveState(); render(); }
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

/* ---------- 시작 ---------- */
(async function init() {
  try {
    const r = await fetch('data/blocks.json', { cache: 'no-cache' });
    DATA = await r.json();
  } catch (e) {
    app.innerHTML = '<p class="loading">자료를 불러오지 못했습니다. 처음 한 번은 인터넷이 연결된 상태로 여세요.</p>'; return;
  }
  DATA.blocks.forEach(b => { byId[b.id] = b; });
  history.replaceState({}, '');
  render();
  if ('serviceWorker' in navigator && location.protocol !== 'file:') navigator.serviceWorker.register('sw.js').catch(() => {});
})();
