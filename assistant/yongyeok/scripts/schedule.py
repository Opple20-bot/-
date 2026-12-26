"""용역 일정: 확정된 날짜만 넣으면 준비할 일과 법정기간을 채우고 지금 할 일을 고른다.

  python schedule.py 용역.json [--today 2027-01-12]   → 용역_공정표.xlsx, 용역_일정.ics, 화면 요약
"""
import argparse, datetime as dt, json, sys
from pathlib import Path

RULES = json.loads((Path(__file__).parent.parent / 'rules' / 'rules.json').read_text(encoding='utf-8'))
D = dt.date.fromisoformat
_years = {}


def off(day):
    if day.weekday() >= 5:
        return True
    if day.year not in _years:
        import holidays
        _years[day.year] = holidays.KR(years=day.year)
    return day in _years[day.year]


def work(day, n):
    """근무일로 n일 뒤(음수면 앞). 0이고 쉬는 날이면 앞 근무일."""
    if n == 0:
        while off(day):
            day -= dt.timedelta(1)
        return day
    step = dt.timedelta(1 if n > 0 else -1)
    n = abs(n)
    while n:
        day += step
        n -= not off(day)
    return day


def after(day, n, unit):
    """시작일을 첫날로 세어 n일을 채운 다음 날."""
    if unit == '일':
        return day + dt.timedelta(n)
    if off(day):
        day = work(day, 1)
    return day + dt.timedelta(1) if n == 1 else work(day, n - 1) + dt.timedelta(1)


def kind(name, plan):
    for n, k in RULES['공통'] + RULES['절차'].get(plan, []):
        if n == name:
            return k
    for word, k in (('설명회', '설명회'), ('보고', '보고회'), ('심의', '심의'), ('위원회', '심의'), ('공람', '공람'), ('열람', '공람'),
                    ('의회', '의회'), ('협의', '협의'), ('고시', '고시'), ('준공', '준공'), ('착수', '착수')):
        if word in name:
            return k
    return '회의'


def build(p, today):
    if p['사업'] not in RULES['절차']:
        raise SystemExit(f"사업은 {', '.join(RULES['절차'])} 가운데 하나로 적으세요.")
    dates = {k: D(v) for k, v in p.get('날짜', {}).items() if v}
    done = set(p.get('완료', []))
    rows, warn = [], []
    for name, day in dates.items():
        k = kind(name, p['사업'])
        rows.append({'날짜': day, '일': name, '구분': '확정 일정', '상위': name, '근거': '입력'})
        for n, what in RULES['준비'][k]:
            rows.append({'날짜': work(day, n), '일': what, '구분': '준비' if n <= 0 else '후속', '상위': name, '근거': '관행(조정 가능)'})
        if off(day):
            warn.append(f'{name} {day}은 쉬는 날입니다.')
        if k == '준공':
            c = RULES['준공검사']
            rows.append({'날짜': day + dt.timedelta(c['일']), '일': '준공검사 기한(통지일부터 14일, 연장 가능)', '구분': '법정', '상위': name, '근거': c['근거']})
    for r in RULES['법정']:
        if r['사업'] != p['사업'] or r['부터'] not in dates:
            continue
        first = after(dates[r['부터']], r['일'], r['셈']) + dt.timedelta(bool(r.get('첫날제외')))
        rows.append({'날짜': first, '일': f"{r['내용']} → {r['까지']} 가능", '구분': '법정', '상위': r['까지'], '근거': r['근거']})
        end = dates.get(r['까지'])
        if end and end < first:
            tail = '의견을 먼저 받았는지 확인하세요.' if r.get('단축') else '기간이 모자랍니다.'
            warn.append(f"{r['까지']} {end}이 {r['내용']}보다 빠릅니다. 가장 이른 날은 {first}입니다. {tail} ({r['근거']})")
    for t in p.get('할일', []):
        rows.append({'날짜': D(t['기한']) if t.get('기한') else None, '일': t['일'], '구분': '회의', '상위': t.get('출처', ''),
                     '근거': '담당: ' + (t.get('담당') or '미정')})
    order = [n for n, _ in RULES['공통'][:3] + RULES['절차'][p['사업']] + RULES['공통'][3:]]
    missing = [n for n in order if n not in dates and n not in done]
    for r in rows:
        key = f"{r['상위']}:{r['일']}" if r['상위'] else r['일']
        fin = r['일'] in done or key in done
        over = r['구분'] in ('준비', '확정 일정') and dates.get(r['상위'], today) < today      # 행사가 끝났으면 준비도 끝난 것으로 본다
        r['상태'] = ('완료' if fin else '종료' if over else '기한 없음' if not r['날짜'] else '기준' if r['구분'] == '법정' else '지남' if r['날짜'] < today
                    else '이번 주' if r['날짜'] <= today + dt.timedelta(7) else '예정')
    rows.sort(key=lambda r: (r['날짜'] or dt.date.max, r['구분'] != '확정 일정'))
    now = [r for r in rows if r['상태'] in ('지남', '이번 주')]
    return rows, now, missing, warn


def excel(p, rows, missing, warn, today, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    wb = Workbook()
    s = wb.active
    s.title = '공정표'
    face, line = '맑은 고딕', Side(style='thin', color='BFBFBF')
    s.append([f"{p['이름']} 공정표"])
    s.append([f"기준일 {today}  ·  법령 확인일 {RULES['기준일']}"])
    s.append([])
    s.append(['날짜', '요일', '할 일', '구분', '연결 일정', '상태', '근거'])
    top = s.max_row
    for r in rows:
        s.append([r['날짜'] or '미정', '월화수목금토일'[r['날짜'].weekday()] if r['날짜'] else '', r['일'], r['구분'], r['상위'], r['상태'], r['근거']])
    for row in s.iter_rows(min_row=1, max_row=s.max_row):
        for c in row:
            c.font = Font(name=face, size=10)
            c.alignment = Alignment(vertical='center', wrap_text=c.row >= top)
            if c.row >= top:
                c.border = Border(top=line, bottom=line, left=line, right=line)
        if row[0].row > top:
            row[0].number_format = 'yyyy-mm-dd'
            row[0].alignment = Alignment(horizontal='left', vertical='center')
            if row[3].value == '확정 일정':
                for c in row:
                    c.font = Font(name=face, size=10, bold=True)
                    c.fill = PatternFill('solid', fgColor='F2F2F2')
            if row[5].value == '지남':
                row[5].font = Font(name=face, size=10, bold=True, color='C00000')
    s['A1'].font = Font(name=face, size=14, bold=True)
    for c in s[top]:
        c.font = Font(name=face, size=10, bold=True)
        c.fill = PatternFill('solid', fgColor='D9D9D9')
    for col, w in zip('ABCDEFG', (13, 6, 46, 11, 22, 10, 40)):
        s.column_dimensions[col].width = w
    s.freeze_panes = f'A{top + 1}'
    s.auto_filter.ref = f'A{top}:G{s.max_row}'
    s.page_setup.orientation, s.page_setup.fitToHeight = 'landscape', 0
    s.sheet_properties.pageSetUpPr.fitToPage = True
    s.print_title_rows = f'{top}:{top}'
    q = wb.create_sheet('확인할 것')
    q.append(['확인할 것'])
    for w in warn:
        q.append([w])
    for m in missing:
        q.append([f'{m}: 날짜가 없습니다.'])
    q.column_dimensions['A'].width = 110
    for row in q.iter_rows():
        row[0].font = Font(name=face, size=10, bold=row[0].row == 1)
        row[0].alignment = Alignment(wrap_text=True, vertical='center')
    wb.save(path)


def ics(p, rows, path):
    esc = lambda t: t.replace('\\', '\\\\').replace(',', '\\,').replace(';', '\\;')
    out = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//yongyeok//KO']
    for i, r in enumerate(rows):
        if not r['날짜'] or r['상태'] in ('완료', '종료', '지남', '기준'):
            continue
        text = f"[{p['꼬리표']}] {r['일']}" + ('' if r['구분'] == '확정 일정' else f" ({r['상위']})" if r['상위'] else '')
        out += ['BEGIN:VEVENT', f'UID:{p["꼬리표"]}-{i}-{r["날짜"]:%Y%m%d}@yongyeok', f'DTSTAMP:{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}',
                f'DTSTART;VALUE=DATE:{r["날짜"]:%Y%m%d}', f'DTEND;VALUE=DATE:{r["날짜"] + dt.timedelta(1):%Y%m%d}', 'SUMMARY:' + esc(text), 'END:VEVENT']
    path.write_text('\r\n'.join(out + ['END:VCALENDAR', '']), encoding='utf-8', newline='')


def main():
    a = argparse.ArgumentParser()
    a.add_argument('file')
    a.add_argument('--today', type=D, default=dt.date.today())
    x = a.parse_args()
    f = Path(x.file)
    p = json.loads(f.read_text(encoding='utf-8'))
    rows, now, missing, warn = build(p, x.today)
    excel(p, rows, missing, warn, x.today, f.with_name(f.stem + '_공정표.xlsx'))
    ics(p, rows, f.with_name(f.stem + '_일정.ics'))
    print(f"{p['이름']} ({x.today})\n\n지금 할 일")
    for r in now:
        print(f"- {r['날짜']} [{r['상태']}] {r['일']} ({r['상위']})")
    print('\n확인할 것')
    for w in warn + [f'{m}: 날짜가 없습니다.' for m in missing]:
        print('-', w)


if __name__ == '__main__':
    main()
