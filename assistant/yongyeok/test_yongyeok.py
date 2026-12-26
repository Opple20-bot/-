import datetime as dt, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / 'scripts'))
import schedule as s, transcribe as t
D = dt.date.fromisoformat

class T(unittest.TestCase):
    def test_holidays(self):
        self.assertTrue(s.off(D('2027-01-01')) and s.off(D('2027-02-08')))        # 신정, 설 연휴
        self.assertEqual(s.work(D('2027-02-05'), 1), D('2027-02-10'))              # 설 연휴와 대체휴일을 건너뛴다
        self.assertEqual(s.work(D('2027-01-04'), -1), D('2026-12-31'))
    def test_public_view(self):
        self.assertEqual(s.after(D('2027-03-02'), 30, '일'), D('2027-04-01'))
        self.assertEqual(s.after(D('2027-03-02'), 14, '근무일'), D('2027-03-20'))
    def test_short_period_warns(self):
        p = {'사업': '정비계획', '날짜': {'주민공람 시작': '2027-03-02', '지방의회 통지': '2027-03-02', '도시계획위원회 심의': '2027-03-25'}}
        w = s.build(p, D('2027-01-01'))[3]
        self.assertEqual(len(w), 2); self.assertIn('2027-04-01', w[0]); self.assertIn('2027-05-02', w[1])
    def test_moved_date_moves_prep(self):
        f = lambda d: [r['날짜'] for r in s.build({'사업': '마스터플랜', '날짜': {'중간보고': d}}, D('2027-01-12'))[0] if '사전검토본' in r['일']][0]
        self.assertEqual(f('2027-02-03'), D('2027-01-27')); self.assertGreater(f('2027-02-24'), f('2027-02-03'))
    def test_done_and_missing(self):
        p = {'사업': '마스터플랜', '날짜': {'중간보고': '2027-02-03'}, '완료': ['착수', '착수보고', '중간보고:보고서 초안']}
        rows, _, miss, _ = s.build(p, D('2027-01-12'))
        self.assertEqual(miss, ['최종보고', '준공'])
        self.assertEqual([r['상태'] for r in rows if r['일'] == '보고서 초안'], ['완료'])
    def test_todo_without_deadline(self):
        rows = s.build({'사업': '마스터플랜', '할일': [{'일': '면적표 통일', '기한': None}]}, D('2027-01-12'))[0]
        self.assertEqual(rows[0]['상태'], '기한 없음')
    def test_past_event_leaves_only_follow_up(self):
        now = s.build({'사업': '정비계획', '날짜': {'도시계획위원회 심의': '2026-12-22'}}, D('2026-12-26'))[1]
        self.assertEqual([(r['날짜'], r['상태']) for r in now], [(D('2026-12-23'), '지남'), (D('2026-12-30'), '이번 주')])
    def test_kind(self):
        self.assertEqual(s.kind('주민설명회', '마스터플랜'), '설명회'); self.assertEqual(s.kind('주간회의', '마스터플랜'), '회의')
    def test_numbers(self):
        n = t.numbers
        self.assertEqual(n('5만 2천'), [52000]); self.assertEqual(n('48,000'), n('4만 8천')); self.assertEqual(n('48 000'), [48000])
        self.assertNotEqual(n('4800으로'), n('48,000으로')); self.assertEqual(n('2조 1,700억'), [2.17e12]); self.assertEqual(n('2개'), [])
        self.assertEqual(n('1월 26일'), [26])
    def test_merge(self):
        self.assertEqual(t.merge([(0, 2, 0), (2.5, 4, 0), (4, 5, 1)]), [[0, 4, 0], [4, 5, 1]])
        self.assertTrue(all(e - b <= 25 for b, e, _ in t.merge([(0, 70, 0)])))

if __name__ == '__main__':
    unittest.main()
