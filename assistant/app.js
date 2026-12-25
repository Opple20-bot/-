{
const C = Core, T = Team, $ = i => document.getElementById(i), esc = T.esc;
const W = ['일', '월', '화', '수', '목', '금', '토'], dl = k => `${+k.slice(5, 7)}월 ${+k.slice(8)}일(${W[C.from(k).getDay()]})`;
const won = v => { if (Math.abs(v) < 5000) return '0원'; const a = Math.abs(Math.round(v / 1e4)), e = Math.floor(a / 1e4), m = a % 1e4; return (v < 0 ? '-' : '') + (e ? e + '억 ' : '') + (m || !e ? m.toLocaleString('ko-KR') + '만' : '') + '원'; };
const link = (u, t) => /^https:\/\//.test(u || '') ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t)}</a>` : esc(t);
const ICON = { chief: 'M4 19h16M6 16a6 6 0 0 1 12 0M12 10V7M10 7h4', plan: 'M5 6h14v14H5zM5 10h14M9 3v4M15 3v4M9 14h2', urban: 'M4 20h16M6 20V9l5-3v14M11 20V11h7v9M14 14h1M14 17h1', doc: 'M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5', exam: 'M4 20l4-1L19 8l-3-3L5 16zM14 7l3 3', money: 'M4 18V9M10 18V5M16 18v-7M20 18H3', body: 'M4 15c4 0 5-5 6-7l3 4 6 2c1 .5 1 3 0 3H4zM4 20h15' };
const av = (id, s) => { const t = T.by(id); return `<span class="av ${s || ''}" style="background:${t.color};color:${t.ink}" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="${ICON[t.id]}"/></svg></span>`; };
const S = { cfg: {}, src: {}, checks: {}, briefs: {}, weekly: {}, monthly: {}, nw: {}, memory: {}, chats: {}, evs: [], cal: 'wait', err: '' };
let db = null, mcp = null, ask = null, tts = null, dict = null, lim = null, chat = { id: '', msgs: [] }, focus = '', busy = null, webOn = false, note = '', reading = '', briefing = false;
const today = () => C.key(new Date()), clock = () => new Date().toTimeString().slice(0, 5), logs = () => S.src.logs || {}, tag = () => (S.cfg.study || {}).tag || '기술사';
const st = i => C.status(i, S.checks, i.key === 'run' ? logs().run : logs().study), view = () => ({ week: 1, money: 1, projects: 1, memory: 1 })[location.hash.slice(1)] ? location.hash.slice(1) : 'home';

/* ── 첫 화면 ── */
const yn = (d, i, l) => `<div class="yn" role="group" aria-label="${esc(l)}">${[['y', '했음'], ['n', '못 함']].map(([v, t]) => `<button type="button" data-a="check" data-d="${d}" data-k="${i.key}" data-v="${v}" aria-pressed="${st(i) === v}">${t}</button>`).join('')}</div>`;
function line(id) {
  const t = today(), x = T.stats(S, t), g = (Array.isArray(S.cfg.goals) ? S.cfg.goals : []).filter(a => a.date && a.date >= t);
  if (id === 'plan') { if (S.cal !== 'ok') return '캘린더 확인 중'; const n = S.evs.filter(e => e.day > t && !C.isStudy(e, tag()))[0]; return n ? `${C.diff(n.day, t)}일 뒤 ${n.title}` : '다가오는 일정 없음'; }
  if (id === 'urban') { const n = C.projects(Array.isArray(S.cfg.projects) ? S.cfg.projects : [], S.evs, [], t).filter(p => p.gap); return S.cal !== 'ok' ? '법령 조문 조회' : n.length ? `후속 일정이 빈 프로젝트 ${n.length}건` : '프로젝트 일정 정상'; }
  if (id === 'doc') { const f = ((S.src.files || {}).list || [])[0]; return f ? `최근 자료 ${+f.modified.slice(5, 7)}월 ${+f.modified.slice(8)}일` : '회의 메모를 붙여 넣으세요'; }
  if (id === 'exam') { const e = g.filter(a => a.name.includes('시험'))[0] || g.filter(a => a.name.includes(tag()))[0]; return e ? `${e.name.includes('시험') ? '시험' : '접수 마감'}까지 ${C.diff(e.date, t)}일` : '시험 목표 없음'; }
  if (id === 'money') return S.src.finance ? `한 달 남는 현금 ${won(C.finance(S.src.finance, t.slice(0, 7)).free)}(예산)` : '가계 자료 없음';
  const w = C.workout(S.cfg.run, t); return w ? `오늘 ${w.title}` : `이번 주 ${x.run.y}/${x.run.plan}회 기록`;
}
function vHome() {
  const t = today(), bk = Object.keys(S.briefs).sort().filter(k => k <= t).pop(), b = S.briefs[bk], w = C.workout(S.cfg.run, t), y = C.add(t, -1);
  const ev = C.on(S.evs, t).map(e => { const i = C.isStudy(e, tag()) && C.studyItems([e], t, t, tag())[0]; return `<div class="slot"><time>${esc(e.time.split('~')[0])}</time><div><p>${link(e.url, e.title)}</p>${i ? yn(t, i, e.title) : ''}</div></div>`; });
  if (w) ev.push(`<div class="slot"><time>운동</time><div><p>${esc(w.title)}</p><em>하프 ${w.week}주차</em>${yn(t, { key: 'run', day: t }, w.title)}</div></div>`);
  const late = [...C.studyItems(S.evs, C.add(t, -6), y, tag()), ...C.workouts(S.cfg.run, C.add(t, -6), y)].filter(i => st(i) === '?').sort((a, b) => b.day.localeCompare(a.day)).slice(0, 4);
  const al = (b || {}).alerts || [], hist = Object.entries(S.chats).sort((a, b) => b[0].localeCompare(a[0])).slice(0, 5);
  return `<div class="hero"><div class="in"><section><small>${dl(t)}${b && bk !== t ? ` · ${dl(bk)}에 만든 브리핑` : b ? ' 브리핑' : ''}</small><h1>${esc(b ? b.headline : '오늘 무엇부터 도와드릴까요?')}</h1>
  <ol class="top">${((b || {}).top || []).map((x, n) => `<li>${av(T.guess(x.t + ' ' + x.why)[0] || 'chief')}<div><b>${esc(x.t)}</b><span>${esc(x.why)}</span></div><button type="button" class="pill ghost" data-a="do" data-n="${n}" aria-label="${esc(x.t)} 맡기기">맡기기</button></li>`).join('')}</ol>
  <div class="acts">${ask ? `<button type="button" class="pill lime" data-a="brief" ${briefing ? 'disabled' : ''}>${briefing ? '일정과 기록을 보는 중' : '지금 기준으로 다시 짜기'}</button>` : ''}${tts && b ? `<button type="button" class="pill ghost" data-a="hear" data-m="brief">${reading === 'brief' ? '그만 듣기' : '브리핑 듣기'}</button>` : ''}</div>${note ? `<p style="margin-top:12px" role="status">${esc(note)}</p>` : ''}</section>
  <section class="day"><h2>오늘 일정</h2>${ev.join('') || `<div class="slot"><time></time><p>${S.cal === 'wait' ? '캘린더를 읽는 중입니다' : S.cal === 'bad' ? '캘린더를 읽지 못했습니다. 연결을 확인해 주세요.' : '등록된 일정이 없습니다'}</p></div>`}<div class="team"><h2>대기 중인 담당</h2>${T.experts.map(e => `<button type="button" class="mem" data-a="focus" data-id="${e.id}">${av(e.id)}<div><b>${e.name}</b><i>${esc(line(e.id))}</i></div><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg></button>`).join('')}</div></section></div></div>
  ${al.length || late.length ? `<div class="warn sec"><div class="in"><h2>놓치기 쉬운 일</h2><ul>${al.map(a => `<li>${esc(a)}</li>`).join('')}${late.map(i => `<li>${dl(i.day)} ${esc(i.title)}, 하셨나요?${yn(i.day, i, i.title)}</li>`).join('')}</ul></div></div>` : ''}
  ${hist.length ? `<div class="in sec"><h2>지난 대화</h2>${hist.map(([k, c]) => `<div class="kv"><button type="button" data-a="open" data-id="${esc(k)}" style="text-align:left;flex:1">${esc(c.title)}</button><span class="mut s" style="align-self:center">${dl(k.slice(0, 10))}</span></div>`).join('')}</div>` : ''}`;
}

const vSolo = () => { const e = T.by(focus); return `<div class="solo">${av(focus)}<h1>${e.name}</h1><p class="mut">${e.job} · ${esc(line(focus))}</p><ul>${e.ask.map(q => `<li><button type="button" data-a="tell" data-q="${esc(q)}">${esc(q)}</button></li>`).join('')}</ul></div>`; };

/* ── 대화 ── */
const cardUI = (m, i) => (m.cards || []).map((c, n) => { const at = `data-m="${i}" data-n="${n}"`;
  if (c.type === 'event') return `<div class="card">${av('plan')}<div><b>${esc(c.title)}</b><small>${dl(c.date)} ${c.start ? c.start + '~' + c.end : '종일'} · ${c.cal === 'work' ? '업무' : '개인'} 캘린더</small>${c.note ? `<small>${esc(c.note)}</small>` : ''}</div>${c.state === 'ask' ? `<button type="button" class="pill key" data-a="add" ${at}>캘린더에 넣기</button><button type="button" class="pill line" data-a="skip" ${at}>넘기기</button>` : `<b class="${c.state === 'bad' ? 'red' : 'mut'} s">${{ wait: '넣는 중', done: '넣었습니다', skip: '넘겼습니다', bad: '확인하지 못했습니다. 캘린더에서 들어갔는지 먼저 보세요.' }[c.state]}</b>`}</div>`;
  if (c.type === 'done') return `<div class="card"><div><b>${dl(c.day)} ${c.kind === 'run' ? '운동' : '공부'} ${c.value === 'y' ? '했음' : '못 함'}</b><small>${c.state === 'undo' ? '되돌렸습니다' : '기록했습니다'}</small></div>${c.state === 'undo' ? '' : `<button type="button" class="pill line" data-a="undo" ${at}>되돌리기</button>`}</div>`;
  return `<div class="card"><div><b>${esc(c.text)}</b><small>${c.state === 'undo' ? '지웠습니다' : '기억했습니다'}</small></div>${c.state === 'undo' ? '' : `<button type="button" class="pill line" data-a="forget" ${at}>지우기</button>`}</div>`; }).join('');
const opsUI = m => m.ops && m.ops.length ? `<div class="table">${m.ops.map(o => o.text && !o.live ? `<details class="op"><summary>${av(o.who, 's')}<b>${T.by(o.who).name}</b><em>의견 보기</em></summary><div class="body">${T.md(o.text)}</div></details>` : `<div class="op ${o.live ? 'live' : ''}"><div class="r">${av(o.who, 's')}<b>${T.by(o.who).name}</b><em>${esc(o.step || (o.live ? '검토 중' : '답하지 못했습니다'))}</em></div></div>`).join('')}</div>` : '';
function msgUI(m, i) {
  if (m.role === 'user') return `<div class="me">${esc(m.text)}</div>`;
  const wait = m.live && !m.text && !(m.ops || []).some(o => o.live);
  return `<article class="ai" data-i="${i}">${av(m.who)}<div><b>${T.by(m.who).name}</b>${opsUI(m)}<div class="body" ${m.live ? '' : 'aria-live="polite"'}>${m.text ? T.md(m.text) : ''}</div>${wait ? `<p class="think">${esc(m.step || '생각하는 중')}</p>` : ''}${m.live && m.text && m.step ? `<p class="think">${esc(m.step)}</p>` : ''}${m.err ? `<p class="err">${esc(m.err)}</p>` : ''}
  ${m.laws && m.laws.length ? `<p class="src">조회한 조문: ${esc(m.laws.join(', '))}</p>` : ''}${m.sources && m.sources.length ? `<div class="src">출처${m.sources.map(s => link(s.url, s.title || s.url)).join('')}</div>` : ''}${cardUI(m, i)}
  ${m.live ? '' : `<div class="tools">${m.text ? `<button type="button" data-a="copy" data-m="${i}">복사</button>` : ''}${tts && m.text ? `<button type="button" data-a="hear" data-m="${i}">${reading === String(i) ? '그만 듣기' : '듣기'}</button>` : ''}${i === chat.msgs.length - 1 && !busy ? '<button type="button" data-a="again">다시 답하기</button>' : ''}</div>`}</div></article>`;
}
const vChat = () => `<div class="chat">${chat.msgs.map(msgUI).join('')}</div>`;

/* ── 현황 화면 ── */
const meter = (n, r) => { const d = r.due || 1; return `<div class="goal"><div class="kv"><h3>${n}</h3><b>${r.lo === null ? '지난 계획 없음' : r.q === r.due ? '기록 없음' : r.lo === r.hi ? r.lo + '%' : r.lo + '~' + r.hi + '%'}</b></div><div class="bar"><i style="width:${r.y / d * 100}%"></i><i class="q" style="width:${r.q / d * 100}%"></i><i class="n" style="width:${r.n / d * 100}%"></i></div><small class="mut">계획 ${r.plan} · 했음 ${r.y} · 못 함 ${r.n} · 기록 없음 ${r.q} · 남음 ${r.left}</small></div>`; };
const page = h => `<div class="in sec">${h}</div>`;
function vWeek() {
  const t = today(), x = T.stats(S, t), m = C.monday(t), wk = Object.keys(S.weekly).sort().pop(), r = S.weekly[wk], f = S.src.finance;
  const blk = (a, n, s, u) => `<section class="pan"><h2>${n} <span class="mut s">${dl(a)}부터</span></h2>${meter('기술사 공부', s)}${meter('러닝 · 근력', u)}</section>`;
  return page(`<div class="duo"><section class="lead"><h1>${esc(r ? r.headline : '이번 주는 진행 중입니다')}</h1>${r ? `<div class="text">${esc(r.text)}</div>` : '<p class="mut">지난주 분석은 월요일 아침에 올라옵니다.</p>'}<div class="acts"><button type="button" class="pill lime" data-a="say" data-q="지난주와 이번 주 공부·운동 기록을 보고 이번 주에 바꿀 것 하나만 정해 줘">지금 분석 맡기기</button></div></section><section class="pan"><h2>목표까지</h2>${(Array.isArray(S.cfg.goals) ? S.cfg.goals : []).map(g => g.date ? `<div class="kv"><span>${esc(g.name)}</span><b>${C.diff(g.date, t) >= 0 ? 'D-' + C.diff(g.date, t) : '종료'}</b></div>` : `<div class="kv"><span>${esc(g.name)}</span><b>${won((f || {}).saved || 0)} / ${won(g.save)}</b></div>`).join('')}</section></div><div class="duo">${blk(m, '이번 주', x.study, x.run)}${blk(C.add(m, -7), '지난주', x.studyPrev, x.runPrev)}</div><p class="mut s" style="margin-top:12px">달성률 왼쪽 값은 확인된 것만, 오른쪽 값은 기록 없는 날을 모두 했다고 볼 때입니다.</p>`);
}
function vMoney() {
  const f = S.src.finance; if (!f) return page('<section class="pan">자산 자료가 아직 없습니다.</section>');
  const t = today(), r = C.finance(f, t.slice(0, 7)), pre = Object.keys(S.nw).sort().filter(k => k < t.slice(0, 7) + '-01').pop(), mk = Object.keys(S.monthly).sort().pop(), x = S.monthly[mk], bar = (n, v, c) => `<div class="goal"><div class="kv"><span>${n}</span><b>${won(v)}</b></div><div class="bar"><i class="${c || ''}" style="width:${Math.max(0, v) / r.asset * 100}%"></i></div></div>`;
  return page(`<div class="duo"><section class="lead"><div><p class="mut">순자산, ${dl(f.asOf)} 기준</p><div class="big">${won(r.net)}</div></div><p>${pre ? '지난달 말보다 ' + won(r.net - S.nw[pre].net) + ' 변했습니다.' : '지난달 기록이 없어 증감은 다음 달부터 나옵니다.'}</p><p class="mut">집값 ${won(f.home)}은 직접 넣은 ${esc(f.homeAsOf)} 값입니다. 5% 내리면 순자산은 ${won(f.home * .05)} 줄어듭니다.</p>${x ? `<h2>${esc(x.headline)}</h2><div class="text">${esc(x.text)}</div>` : ''}<div class="acts"><button type="button" class="pill lime" data-a="focus" data-id="money">자산 매니저와 상의</button></div></section><section class="pan"><h2>자산과 부채</h2>${bar('집', f.home)}${bar('금융자산', r.fin)}${bar('주택담보대출', r.mort, 'n')}${bar('신용대출', f.credit.bal, 'n')}</section></div>
  <div class="duo"><section class="pan"><h2>한 달 현금흐름(예산 기준)</h2>${[['소득', r.income], ['고정비 · 생활비', -r.spend], ['대출 이자', -r.interest], ['목적 통장 저축', -r.purpose], ['주담대 원금 상환', -r.principal]].map(([n, v]) => `<div class="kv"><span>${n}</span><b>${won(v)}</b></div>`).join('')}<div class="kv"><b>남는 현금</b><b>${won(r.free)}</b></div></section><section class="pan"><h2>순자산이 느는 속도(예산 기준)</h2><div class="big">${won(r.netUp)}</div><p class="mut">매달, 남는 현금과 목적 저축과 원금 상환의 합입니다. 투자 손익과 집값 변동은 뺐습니다.</p>${f.txCount ? '' : '<p class="red" style="margin-top:10px"><b>실제 지출 기록이 0건이라 아직 예산일 뿐입니다.</b></p>'}</section></div>`);
}
function vProjects() {
  const t = today(); return page(`<div class="duo">${C.projects(Array.isArray(S.cfg.projects) ? S.cfg.projects : [], S.evs, (S.src.files || {}).list, t).map(p => `<section class="pan"><h2>${esc(p.name)}</h2><div class="kv"><span>다음 일정</span><b class="${p.gap ? 'red' : ''}">${p.next ? esc(p.next.title) + ' · ' + dl(p.next.day) : S.cal === 'ok' ? '등록된 일정 없음' : '확인 안 됨'}</b></div><div class="kv"><span>지난 일정</span><b>${p.last ? esc(p.last.title) + ' · ' + p.since + '일 전' : '없음'}</b></div>${p.files.map(f => `<div class="kv s"><span>${link(f.url, f.title)}</span></div>`).join('')}<div class="acts"><button type="button" class="pill key" data-a="say" data-q="${esc(p.name)}의 다음 단계와 후속 일정을 정리하고, 캘린더에 넣을 일정을 제안해 줘">다음 단계 맡기기</button></div></section>`).join('')}</div>`);
}
const vMemory = () => page(`<h2>비서가 기억하는 것</h2><p class="mut" style="margin-bottom:12px">대화에서 알게 된 선호와 결정입니다. "앞으로 이렇게 해 줘", "이건 기억해 둬"라고 말하면 늘어납니다.</p>${Object.entries(S.memory).sort((a, b) => String(b[1].at).localeCompare(a[1].at)).map(([k, m]) => `<div class="kv"><span style="align-self:center">${esc(m.text)}</span><button type="button" class="pill line" data-a="drop" data-id="${esc(k)}">지우기</button></div>`).join('') || '<section class="pan">아직 없습니다.</section>'}`);

function draw(stay) {
  const v = view(), el = $('view'), y = el.scrollTop, a = document.activeElement, f = a && el.contains(a) && a.dataset.a ? '[' + Object.entries(a.dataset).map(([k, x]) => `data-${k}="${CSS.escape(x)}"`).join('][') + ']' : '';
  document.querySelectorAll('header a').forEach(x => x.getAttribute('href') === '#' + v ? x.setAttribute('aria-current', 'page') : x.removeAttribute('aria-current'));
  const open = [...el.querySelectorAll('details')].map(d => d.open), chatting = v === 'home' && chat.msgs.length;
  el.innerHTML = (S.err ? `<p class="in err" role="alert" style="padding-block:12px">${esc(S.err)}</p>` : '') + (chatting ? vChat() : v === 'home' && focus ? vSolo() : { home: vHome, week: vWeek, money: vMoney, projects: vProjects, memory: vMemory }[v]());
  el.querySelectorAll('details').forEach((d, i) => { d.open = !!open[i]; }); if (f) try { el.querySelector(f)?.focus({ preventScroll: true }); } catch {}
  if (stay !== 'end') el.scrollTop = y; else el.scrollTop = el.scrollHeight;
  $('new').hidden = !chat.msgs.length && !focus; $('new').textContent = chat.msgs.length ? '새 대화' : '첫 화면'; const p = T.by(focus);
  $('who').hidden = !focus; $('who').innerHTML = focus ? `${av(focus, 's')}<b>${p.name}</b>와 대화 중<button type="button" id="all">전체 비서로</button>` : '';
  const sg = busy || v !== 'home' ? [] : focus || chat.msgs.length ? [] : ['오늘 하루 계획 짜 줘', '저녁에 공부랑 운동 둘 다 가능해?', '회의 메모 정리해 줘'];
  $('sug').hidden = !sg.length; $('sug').innerHTML = sg.map(s => `<button type="button">${esc(s)}</button>`).join('');
  $('ico').setAttribute('d', busy ? 'M8 8h8v8H8z' : 'M12 19V5M6 11l6-6 6 6'); $('send').setAttribute('aria-label', busy ? '멈추기' : '보내기');
}
let tick = 0; const near = () => { const e = $('view'); return e.scrollHeight - e.scrollTop - e.clientHeight < 160; };
const soon = () => { if (!tick) tick = setTimeout(() => { tick = 0; if (view() === 'home') draw(near() ? 'end' : ''); }, 120); };

/* ── AI 호출 ── */
const WHY = { rate_limited: '지금은 사용량 한도에 닿았습니다. 잠시 뒤 다시 시도해 주세요.', not_granted: 'Claude 사용이 허용되지 않아 답할 수 없습니다. 페이지를 새로 고치면 다시 허용할 수 있습니다.', sampling_disabled: '이 계정에서는 Claude를 쓸 수 없습니다.', refused: '이 요청에는 답할 수 없습니다. 표현을 바꿔 보세요.', session_expired: '다시 로그인해 주세요.', cancelled: '멈췄습니다.' };
const why = e => WHY[e && e.code] || '답을 받지 못했습니다. 다시 시도해 주세요.';
const read = r => { let p = r.payload; if (p === undefined || p === null) p = ((r.content || []).find(c => c.text) || {}).text || ''; return typeof p === 'string' ? p : p.text || JSON.stringify(p); };
function kit(m, step) {
  const s = (name, description, properties, required, execute) => ({ name, description, inputSchema: { type: 'object', properties, required }, execute }), str = d => ({ type: 'string', description: d });
  const a = [
    s('propose_event', '일정 등록 카드를 사용자에게 보여 준다. 사용자가 버튼을 눌러야 캘린더에 들어간다.', { title: str('제목. 업무면 [꼬리표]로 시작'), date: str('YYYY-MM-DD'), start: str('HH:MM, 종일이면 생략'), end: str('HH:MM, 종일이면 생략'), note: str('메모, 생략 가능'), calendar: { type: 'string', enum: ['work', 'personal'] } }, ['title', 'date'], i => { const c = T.event(i); if (m.cards.filter(x => x.type === 'event').length > 7) throw new Error('한 번에 8개까지만 제안한다'); if (!m.cards.some(x => x.type === 'event' && x.title === c.title && x.date === c.date)) m.cards.push(c); soon(); return '카드를 보여 주었다. 아직 등록되지 않았다.'; }),
    s('record_done', '사용자가 직접 말한 공부 또는 운동 실행 여부를 기록한다. 추측으로 쓰지 않는다.', { day: str('YYYY-MM-DD, 오늘 또는 지난날'), kind: { type: 'string', enum: ['study', 'run'] }, value: { type: 'string', enum: ['y', 'n'] } }, ['day', 'kind', 'value'], async i => { const d = String(i.day); if (!/^\d{4}-\d{2}-\d{2}$/.test(d) || d > today() || !['study', 'run'].includes(i.kind) || !['y', 'n'].includes(i.value)) throw new Error('값이 맞지 않는다'); const was = (S.checks[d] || {})[i.kind] || null; await setCheck(d, i.kind, i.value); m.cards.push({ type: 'done', day: d, kind: i.kind, value: i.value, was, state: 'ok' }); soon(); return '기록했다'; }),
    s('remember', '사용자가 말한 선호, 결정, 사실을 다음 대화에서도 쓰도록 한 문장으로 저장한다.', { fact: str('한 문장') }, ['fact'], async i => { const x = String(i.fact || '').trim().slice(0, 200); if (!x) throw new Error('fact가 비었다'); if (/\d{6}-?[1-4]\d{6}|(\d{4}[- ]?){3}\d{4}|비밀번호/.test(x)) throw new Error('민감한 정보는 저장하지 않는다'); if (!db) throw new Error('저장소에 연결되지 않았다'); const k = 'm' + Date.now() + Math.floor(Math.random() * 1e3); await db.doc('memory/' + k).set({ text: x, at: today() + ' ' + clock() }); m.cards.push({ type: 'memo', id: k, text: x, state: 'ok' }); soon(); return '저장했다'; })];
  if (mcp && ['urban', 'exam', 'doc'].includes(m.role2 || m.who)) {
    const call = async (t, i, g) => { try { return read(await mcp.callTool('LAW MCP1', t, i, { signal: g.signal })).slice(0, 12000); } catch { throw new Error('법령 조회 실패. 조문 미확인으로 답한다'); } };
    a.push(s('search_law', '법령·조례·행정규칙 이름으로 찾아 lawId와 시행일을 돌려준다. 법령 이름만 넣고 개인 정보는 넣지 않는다.', { query: str('법령명, 예: 도시 및 주거환경정비법') }, ['query'], (i, g) => { step(`「${String(i.query).slice(0, 24)}」 찾는 중`); return call('search_law', { query: String(i.query), display: 10 }, g); }),
      s('get_law_text', '법령 조문의 현행 원문을 돌려준다.', { lawId: str('search_law가 준 법령ID'), jo: str('예: 제8조'), name: str('표시용 법령명') }, ['lawId', 'jo', 'name'], async (i, g) => { step(`${String(i.name || '').slice(0, 20)} ${i.jo} 읽는 중`); const r = await call('get_law_text', { lawId: String(i.lawId), jo: String(i.jo) }, g), n = `${i.name} ${i.jo}`; if (!m.laws.includes(n)) m.laws.push(n); return r; }));
  }
  return a;
}
const go = (m, p, sig, onText, step) => ask(p, { signal: sig, cache: false, onText: ({ text }) => onText(text), ...(lim && lim.tools ? { tools: kit(m, step || (x => { m.step = x; soon(); })) } : {}) });
async function send(q, fresh) {
  q = q.trim(); if (!q || busy) return; if (location.hash !== '#home') location.hash = 'home';
  if (!ask) { S.err = '이 화면에서는 비서가 답할 수 없습니다. claude.ai에서 열어 주세요.'; return draw(); }
  if (tts && reading) tts.stop(); S.err = ''; if (!chat.id) chat.id = today() + '-' + Date.now();
  const hist = chat.msgs.slice(), last = (hist.filter(m => m.role === 'ai').pop() || {}).who; if (!fresh) chat.msgs.push({ role: 'user', text: q }); else hist.pop();
  const m = { role: 'ai', who: focus || 'chief', text: '', ops: [], cards: [], laws: [], sources: [], live: true, step: '생각하는 중' }; chat.msgs.push(m);
  const ctl = busy = new AbortController(), sig = ctl.signal, web = webOn; draw('end');
  try {
    let who = focus ? [focus] : null;
    if (!who) { m.step = '맞는 담당을 찾는 중'; soon(); try { who = T.picked(await ask.json(T.route(q, last), { modelTier: 'quick', signal: sig, cache: false })); } catch (e) { if (['cancelled', 'not_granted', 'rate_limited', 'sampling_disabled'].includes(e && e.code)) throw e; } if (!who) who = T.guess(q); }
    if (web) { m.who = who[0] || 'chief'; m.step = '웹에서 최신 자료를 찾는 중'; draw('end'); const r = await ask(T.web(m.who, q), { webSearch: true, signal: sig, cache: false, onText: ({ text }) => { m.text = text; soon(); } }); m.text = r.text; m.sources = (r.sources || []).slice(0, 8).map(s => ({ url: String(s.url), title: String(s.title || '') })); }
    else if (who.length < 2) { m.who = who[0] || 'chief'; m.step = '자료를 보는 중'; draw('end'); const r = await go(m, T.prompt(m.who, S, today(), clock(), hist, q, T.alone), sig, t => { m.text = t; m.step = ''; soon(); }); m.text = r.text; if (r.truncated) m.err = '답이 길어 중간에 끊겼습니다. 나누어 물어봐 주세요.'; }
    else {
      m.ops = who.map(w => ({ who: w, text: '', live: true, step: '검토 중' })); draw('end');
      const res = await Promise.allSettled(m.ops.map(async o => { const box = { who: o.who, cards: m.cards, laws: m.laws }; try { o.text = (await go(box, T.prompt(o.who, S, today(), clock(), hist, q, T.meeting), sig, () => {}, x => { o.step = x; soon(); })).text; } finally { o.live = false; o.step = ''; soon(); } }));
      const got = m.ops.filter(o => o.text), bad = res.find(r => r.status === 'rejected'); if (sig.aborted) throw { code: 'cancelled' }; if (!got.length) throw bad.reason;
      m.step = '의견을 모으는 중'; soon();
      const miss = m.ops.filter(o => !o.text).map(o => T.by(o.who).name), r = await ask(T.prompt('chief', S, today(), clock(), hist, q, T.merge(got) + (miss.length ? `\n답하지 못한 담당: ${miss.join(', ')}` : '')), { signal: sig, cache: false, onText: ({ text }) => { m.text = text; m.step = ''; soon(); } }); m.text = r.text;
    }
  } catch (e) { if (e && e.code === 'refused') m.text = ''; else if (e && e.text && !m.text && !(m.ops || []).length) m.text = e.text; m.err = why(e); }
  m.live = false; m.step = ''; m.ops.forEach(o => { o.live = false; o.step = ''; }); busy = null; draw(near() ? 'end' : ''); save();
}
const save = () => { if (!db || !chat.id || !chat.msgs.length) return; const u = chat.msgs.find(m => m.role === 'user'); db.doc('chats/' + chat.id).set(JSON.parse(JSON.stringify({ title: (u ? u.text : '대화').slice(0, 60), at: today() + ' ' + clock(), msgs: chat.msgs.slice(-40) }))).catch(() => { S.err = '대화를 저장하지 못했습니다.'; draw(); }); };
async function setCheck(d, k, v) { if (!db) throw new Error('저장소에 연결되지 않았다'); const was = S.checks[d]; S.checks[d] = { ...was, [k]: v }; try { await db.doc('checks/' + d).set({ ...S.checks[d] }); } catch (e) { S.checks[d] = was || {}; throw e; } }
async function rebrief() {
  if (briefing) return; briefing = true; note = ''; draw(); const t = today();
  try { const b = T.okBrief(await ask.json(T.brief(S, t, clock()), { cache: false })); if (!b) throw {}; const x = { ...b, date: t, at: t + ' ' + clock() }; S.briefs[t] = x; await db.doc('briefs/' + t).set(x); note = '방금 새로 짰습니다.'; } catch (e) { note = why(e); }
  briefing = false; draw();
}

/* ── 조작 ── */
const reset = () => { if (busy) busy.abort(); chat = { id: '', msgs: [] }; note = ''; };
const ACT = {
  check: async d => { const now = (S.checks[d.d] || {})[d.k]; try { S.err = ''; const p = setCheck(d.d, d.k, now === d.v ? null : d.v); draw(); await p; } catch { S.err = '저장하지 못했습니다. 다시 눌러 주세요.'; draw(); } },
  do: d => { const b = S.briefs[Object.keys(S.briefs).sort().filter(k => k <= today()).pop()].top[+d.n]; reset(); focus = ''; send(`오늘 할 일 "${b.t}"을 맡길게. 바로 실행할 수 있게 순서와 필요한 것을 정리해 줘.`); },
  brief: rebrief, focus: d => { reset(); focus = d.id; location.hash = 'home'; draw(); $('view').scrollTop = 0; if (!matchMedia('(pointer:coarse)').matches) $('q').focus(); },
  tell: d => send(d.q), say: d => { reset(); focus = ''; send(d.q); }, open: d => { const c = S.chats[d.id]; reset(); chat = { id: d.id, msgs: structuredClone(c.msgs || []) }; focus = ''; draw('end'); },
  copy: async d => { const b = event.target; try { await navigator.clipboard.writeText(chat.msgs[+d.m].text); b.textContent = '복사했습니다'; } catch { b.textContent = '복사하지 못했습니다'; } },
  again: () => { const m = chat.msgs.pop(), u = chat.msgs[chat.msgs.length - 1]; if (!u || u.role !== 'user') { chat.msgs.push(m); return; } send(u.text, true); },
  hear: d => { if (reading === d.m) return tts.stop(); const b = S.briefs[Object.keys(S.briefs).sort().filter(k => k <= today()).pop()], x = d.m === 'brief' ? [b.headline, ...b.top.map(i => i.t + '. ' + i.why), ...(b.alerts || [])].join('\n') : chat.msgs[+d.m].text; const id = d.m; reading = id; draw(); tts.speak(T.plain(x), { language: 'ko' }).catch(e => { if (e && e.code === 'not_granted') tts = null; }).finally(() => { if (reading === id) { reading = ''; draw(); } }); },
  add: async d => { const c = chat.msgs[+d.m].cards[+d.n]; if (c.state !== 'ask') return; c.state = 'wait'; draw(); try { if (!mcp || !S.cfg.calendars) throw 0; await mcp.callTool('Google Calendar', 'create_event', T.payload(c, S.cfg.calendars)); c.state = 'done'; cal(); } catch { c.state = 'bad'; } draw(); if (!busy) save(); },
  skip: d => { chat.msgs[+d.m].cards[+d.n].state = 'skip'; draw(); if (!busy) save(); },
  undo: async d => { const c = chat.msgs[+d.m].cards[+d.n]; try { await setCheck(c.day, c.kind, c.was); c.state = 'undo'; save(); } catch { S.err = '되돌리지 못했습니다.'; } draw(); },
  forget: async d => { const c = chat.msgs[+d.m].cards[+d.n]; try { await db.doc('memory/' + c.id).delete(); c.state = 'undo'; save(); } catch { S.err = '지우지 못했습니다.'; } draw(); },
  drop: async d => { try { await db.doc('memory/' + d.id).delete(); } catch { S.err = '지우지 못했습니다.'; draw(); } }
};
$('view').addEventListener('click', e => { const b = e.target.closest('[data-a]'); if (b) ACT[b.dataset.a](b.dataset); });
$('new').onclick = () => { reset(); focus = ''; location.hash = 'home'; draw(); $('view').scrollTop = 0; };
$('who').onclick = e => { if (e.target.id === 'all') { focus = ''; draw(); $('q').focus(); } };
$('sug').onclick = e => { const b = e.target.closest('button'); if (!b) return; if (/메모/.test(b.textContent)) { focus = 'doc'; draw(); $('q').value = '아래 회의 메모를 결정사항, 할 일, 미결사항으로 정리해 줘.\n\n'; size(); $('q').focus(); } else send(b.textContent); };
const size = () => { const q = $('q'); q.style.height = 'auto'; q.style.height = Math.min(q.scrollHeight, 180) + 'px'; };
$('q').oninput = size; $('q').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !matchMedia('(pointer:coarse)').matches) { e.preventDefault(); if (!busy) $('f').requestSubmit(); } };
$('f').onsubmit = e => { e.preventDefault(); if (busy) return busy.abort(); const v = $('q').value; if (!v.trim()) return $('q').focus(); if (dict) dict.stop().catch(() => {}); $('q').value = ''; size(); send(v); };
$('web').onclick = () => { webOn = !webOn; $('web').setAttribute('aria-pressed', webOn); $('hint').textContent = webOn ? '웹 검색을 켜면 입력한 문장만 보냅니다. 일정·가계 자료와 앞 대화는 쓰지 않습니다.' : 'AI 담당입니다. 법률·투자·건강의 최종 결정 전에는 원문과 전문가를 확인하세요.'; };
addEventListener('hashchange', () => { draw(); if (!(view() === 'home' && chat.msgs.length)) $('view').scrollTop = 0; });

/* ── 자료 연결 ── */
async function cal() {
  const c = S.cfg.calendars; if (!c) return; if (!mcp) { S.cal = 'bad'; return draw(); }
  const t = today(), a = C.add(C.monday(t), -7) + 'T00:00:00', z = C.add(t, 60) + 'T00:00:00';
  const got = await Promise.allSettled(Object.entries(c).map(async ([n, id]) => { let out = [], pt; do { const r = await mcp.callTool('Google Calendar', 'list_events', { calendarId: id, startTime: a, endTime: z, orderBy: 'startTime', pageSize: 250, ...(pt ? { pageToken: pt } : {}) }); let p = r.payload; if (typeof p === 'string') p = JSON.parse(p); out.push(...(p.events || [])); pt = p.nextPageToken; } while (pt); return C.events(out, n); }));
  S.evs = got.flatMap(g => g.status === 'fulfilled' ? g.value : []).sort((x, y) => (x.day + x.time).localeCompare(y.day + y.time)); S.cal = got.every(g => g.status === 'fulfilled') ? 'ok' : 'bad'; if (busy) soon(); else draw();
}
async function start(d) {
  if (d && d.chat) { chat = d.chat; focus = d.focus || ''; $('q').value = d.q || ''; chat.msgs.forEach(m => { if (m.live) { m.live = false; m.step = ''; m.err = '화면이 새로 바뀌어 답이 끊겼습니다.'; (m.ops || []).forEach(o => { o.live = false; }); } }); }
  draw(chat.msgs.length ? 'end' : ''); size(); if (!window.claude) { S.err = '이 화면은 claude.ai에서 열어야 비서가 답할 수 있습니다.'; S.cal = 'bad'; return draw(); }
  claude.use('sample').then(async s => { ask = s; if (s) { lim = await s.limits().catch(() => null); $('web').hidden = !(lim && lim.webSearch); } draw(); });
  claude.use('tts').then(t => { tts = t; if (t) { t.onState(({ state }) => { if (state === 'idle' && reading) { reading = ''; draw(); } }); draw(); } });
  claude.use('dictation').then(x => { if (!x) return; dict = x; let base = '', on = false; $('mic').hidden = false; const put = t => { $('q').value = (base + ' ' + t).trim(); size(); };
    x.onPartial(({ text }) => put(text)); x.onFinal(({ text }) => { put(text); base = $('q').value; }); x.onState(({ state }) => { on = state === 'listening'; $('mic').setAttribute('aria-pressed', on); });
    $('mic').onclick = () => { if (on) return x.stop().catch(() => {}); base = $('q').value; x.start().catch(e => { if (e && e.code === 'not_granted') $('mic').hidden = true; }); }; });
  const link2 = claude.use('mcp').then(m => { mcp = m; }).catch(() => {});
  db = await claude.use('db'); if (!db) { S.err = '저장소에 연결하지 못했습니다.'; S.cal = 'bad'; return draw(); } let asked = 0;
  const map = { config: 'cfg', src: 'src', checks: 'checks', briefs: 'briefs', weekly: 'weekly', monthly: 'monthly', nw: 'nw', memory: 'memory', chats: 'chats' };
  for (const [c, k] of Object.entries(map)) db.collection(c).onSnapshot(s => { const o = {}; s.docs.forEach(x => { const v = x.data(); o[x.id] = k === 'cfg' && v.list ? v.list : v; }); S[k] = o; if (k === 'cfg' && !asked && o.calendars) { asked = 1; link2.then(cal); } if (busy) soon(); else draw(); }, () => { S.err = '일부 자료를 읽지 못했습니다.'; draw(); });
}
document.addEventListener('visibilitychange', () => { if (!document.hidden && S.cal === 'ok') cal().catch(() => {}); });
const hot = window.claude && claude.hot; if (hot && hot.snapshot) hot.snapshot(() => JSON.parse(JSON.stringify({ chat, focus, q: $('q').value })));
const boot = d => start(d).catch(() => { S.err = '시작하지 못했습니다. 새로 고쳐 주세요.'; draw(); });
if (hot && hot.ready) hot.ready(boot); else boot((hot || {}).data || {});
}
