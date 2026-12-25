/* 개인비서 계산 모듈. 화면·저장소와 무관한 순수 함수만 둔다. 개인 수치는 넣지 않는다(공개 저장소). */
(function (root, make) {
  if (typeof module === 'object' && module.exports) module.exports = make(); else root.Core = make();
})(typeof self !== 'undefined' ? self : this, function () {
  const DAY = 864e5, p2 = n => String(n).padStart(2, '0');
  const key = d => d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate());
  const from = s => { const [y, m, d] = String(s).slice(0, 10).split('-').map(Number); return new Date(y, m - 1, d); };
  const add = (k, n) => { const d = from(k); return key(new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)); };
  const diff = (a, b) => Math.round((from(a) - from(b)) / DAY);
  const monday = k => add(k, -((from(k).getDay() + 6) % 7));
  const num = v => Number(v) || 0;

  /* 캘린더 응답 → {id, day, end, time, title, note, cal}. 종일 일정의 끝 날짜는 구글 규칙(끝 다음 날)이라 하루 뺀다 */
  function events(list, cal) {
    return (list || []).filter(e => e && e.status !== 'cancelled' && e.start).map(e => {
      const all = !!e.start.date, day = all ? e.start.date : String(e.start.dateTime).slice(0, 10);
      return {
        id: e.id, cal, title: e.summary || '(제목 없음)', note: e.description || '', url: e.htmlLink || '', day, all,
        end: all ? (e.end && e.end.date ? add(e.end.date, -1) : day) : day,
        time: all ? '종일' : String(e.start.dateTime).slice(11, 16) + '~' + String((e.end || {}).dateTime || '').slice(11, 16)
      };
    }).sort((a, b) => (a.day + (a.all ? '' : a.time)).localeCompare(b.day + (b.all ? '' : b.time)));
  }
  const on = (evs, k) => evs.filter(e => e.day <= k && k <= e.end);

  const isStudy = (e, tag) => !e.all && e.title.startsWith(tag || '기술사');
  /* 판정 순서: 캘린더의 「못 함」 → 내가 누른 표시 → 앱 기록 → 미확인. 미확인을 실패로 세지 않는다 */
  function status(item, checks, logDays) {
    if (item.missed) return 'n';
    const c = ((checks || {})[item.day] || {})[item.key];
    if (c === 'y' || c === 'n') return c;
    return (logDays || []).includes(item.day) ? 'y' : '?';
  }
  function tally(items, checks, logDays, today) {
    const r = { plan: items.length, y: 0, n: 0, q: 0, left: 0 };
    items.forEach(i => { const s = status(i, checks, logDays); if (s === '?' && i.day >= today) r.left++; else r[s === '?' ? 'q' : s]++; });
    const due = r.plan - r.left;
    r.due = due; r.lo = due ? Math.round(r.y / due * 100) : null; r.hi = due ? Math.round((r.y + r.q) / due * 100) : null;
    return r;
  }
  const studyItems = (evs, a, b, tag) => evs.filter(e => isStudy(e, tag) && e.day >= a && e.day <= b)
    .map(e => ({ key: 'study', day: e.day, title: e.title, missed: /못 함/.test(e.title) }));

  /* 운동 계획: {start, race, days:{'2':제목,'4':제목}, weeks:[[토,일],…]} */
  function workout(plan, k) {
    if (!plan || !plan.start || k < plan.start || k > plan.race) return null;
    const wd = from(k).getDay(), w = Math.floor(diff(k, plan.start) / 7), wk = (plan.weeks || [])[w] || [];
    const t = wd === 6 ? wk[0] : wd === 0 ? wk[1] : ((wk[2] || {})[wd] || (plan.days || {})[wd]);
    return t && t !== '휴식' ? { week: w + 1, title: t } : null;
  }
  function workouts(plan, a, b) {
    const r = []; for (let k = a; k <= b; k = add(k, 1)) { const w = workout(plan, k); if (w) r.push({ key: 'run', day: k, title: w.title }); } return r;
  }

  /* 원리금균등: 첫 납부월부터 해당 월까지 낸 뒤의 잔액과 그달 이자·원금 */
  function mortgage(m, ym) {
    const [fy, fm] = m.first.split('-').map(Number), [y, mo] = ym.split('-').map(Number);
    const n = Math.max(0, (y - fy) * 12 + mo - fm + 1), r = num(m.rate) / 1200;
    let b = num(m.start), i = 0, p = 0;
    for (let x = 0; x < n && b > 0; x++) { i = b * r; p = Math.min(b, num(m.pay) - i); b -= p; }
    return { bal: Math.round(b), interest: Math.round(i), principal: Math.round(p) };
  }
  function finance(f, ym) {
    const m = mortgage(f.mort, ym), ci = Math.round(num(f.credit.bal) * num(f.credit.rate) / 1200);
    const fin = num(f.stock) + num(f.isa) + num(f.pension) + num(f.cash), asset = num(f.home) + fin, debt = m.bal + num(f.credit.bal);
    const interest = m.interest + ci, spend = num(f.plan.fixed) + num(f.plan.living), income = num(f.plan.income);
    /* 저축성(목적 통장)은 비용이 아니므로 따로 두고, 원금상환은 부채 감소 → 순자산 증가로 본다 */
    return { mort: m.bal, fin, asset, debt, net: asset - debt, ltvAll: asset ? Math.round(debt / asset * 1000) / 10 : 0,
      income, spend, purpose: num(f.plan.purpose), interest, principal: m.principal,
      free: income - spend - num(f.plan.purpose) - interest - m.principal, netUp: income - spend - interest };
  }

  /* 프로젝트: 「[꼬리표]」 일정으로 지난·다음 일정을 찾고, 다음 일정이 없으면 표시 */
  function projects(list, evs, files, today) {
    return (list || []).map(p => {
      const mine = evs.filter(e => e.title.includes('[' + p.tag + ']'));
      const next = mine.find(e => e.end >= today) || null, last = mine.filter(e => e.end < today).pop() || null;
      return { ...p, next, last, files: (files || []).filter(f => f.tag === p.tag).slice(0, 3), gap: !next, since: last ? diff(today, last.end) : null };
    });
  }
  return { key, from, add, diff, monday, events, on, isStudy, status, tally, studyItems, workout, workouts, mortgage, finance, projects };
});
