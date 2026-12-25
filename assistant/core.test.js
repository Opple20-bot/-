const t = require('node:test'), a = require('node:assert'), C = require('./core.js');
const ev = (s, d, e, all) => all ? { id: s, summary: s, start: { date: d }, end: { date: e } } : { id: s, summary: s, start: { dateTime: d + 'T19:30:00+09:00' }, end: { dateTime: d + 'T21:00:00+09:00' } };
t('종일 일정의 끝 날짜와 연속 일정', () => {
  const e = C.events([ev('[A] 보고', '2026-12-17', '2026-12-19', 1)], 'work');
  a.equal(e[0].end, '2026-12-18'); a.equal(C.on(e, '2026-12-18').length, 1); a.equal(C.on(e, '2026-12-19').length, 0);
});
t('주 시작은 월요일, 연말도 맞음', () => { a.equal(C.monday('2027-01-03'), '2026-12-28'); a.equal(C.monday('2026-12-28'), '2026-12-28'); });
t('미확인은 실패로 세지 않고 달성률을 범위로 낸다', () => {
  const e = C.events([ev('기술사 1', '2026-12-14'), ev('기술사 (못 함 → 다음)', '2026-12-15'), ev('기술사 3', '2026-12-16'), ev('기술사 4', '2026-12-17'), ev('기술사 5', '2026-12-20')]);
  const r = C.tally(C.studyItems(e, '2026-12-14', '2026-12-20'), { '2026-12-16': { study: 'y' } }, ['2026-12-14', '2026-12-15'], '2026-12-18');
  a.deepEqual([r.plan, r.y, r.n, r.q, r.left, r.lo, r.hi], [5, 2, 1, 1, 1, 50, 75]);
});
t('기간 전 달성률은 0%가 아니라 없음', () => { const r = C.tally([{ key: 'run', day: '2027-01-02' }], {}, [], '2027-01-01'); a.equal(r.lo, null); });
t('운동 계획: 요일·주차·예외·기간 밖', () => {
  const p = { start: '2026-12-21', race: '2027-01-03', days: { 2: '근력 A', 4: '근력 B' }, weeks: [['토1', '일1'], ['휴식', '레이스', { 4: '이지런' }]] };
  a.equal(C.workout(p, '2026-12-22').title, '근력 A'); a.equal(C.workout(p, '2026-12-26').title, '토1');
  a.equal(C.workout(p, '2026-12-31').title, '이지런'); a.equal(C.workout(p, '2027-01-02'), null); a.equal(C.workout(p, '2027-01-04'), null);
  a.equal(C.workouts(p, '2026-12-21', '2026-12-27').length, 4);
});
t('원리금균등 잔액', () => {
  const m = C.mortgage({ start: 1200000, rate: 12, pay: 112000, first: '2026-01' }, '2026-02');
  a.equal(m.bal, 999000); a.equal(m.interest, 11000); a.equal(m.principal, 101000);
});
t('현금흐름과 순자산 증가를 구분한다', () => {
  const f = C.finance({ home: 1000, stock: 100, isa: 0, pension: 0, cash: 0, mort: { start: 1200000, rate: 12, pay: 112000, first: '2026-01' }, credit: { bal: 0, rate: 5 }, plan: { income: 500000, fixed: 100000, living: 50000, purpose: 30000 } }, '2026-01');
  a.equal(f.interest, 12000); a.equal(f.principal, 100000); a.equal(f.free, 208000); a.equal(f.netUp, 338000);
  a.equal(f.netUp, f.free + f.purpose + f.principal);
});
t('프로젝트: 다음 일정이 없으면 표시', () => {
  const e = C.events([ev('[A] 심의', '2026-12-17', '2026-12-18', 1), ev('[B] 착수', '2027-01-05', '2027-01-06', 1)]);
  const r = C.projects([{ tag: 'A' }, { tag: 'B' }], e, [], '2026-12-26');
  a.equal(r[0].gap, true); a.equal(r[0].since, 9); a.equal(r[1].next.day, '2027-01-05');
});
