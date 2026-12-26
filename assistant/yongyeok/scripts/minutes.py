"""정리한 회의 내용(JSON)을 회의록 한글 파일로 만든다.

  python minutes.py 회의.json [--template 양식폴더]   → 회의_회의록.hwpx
"""
import argparse, glob, json, os, sys, zipfile
from pathlib import Path

HERE = Path(__file__).parent.parent
NS = 'http://www.hancom.co.kr/hwpml/2011/'
SHELL = {
    'version.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><hv:HCFVersion xmlns:hv="' + NS + 'version" tagetApplication="WORDPROCESSOR" major="5" minor="1" micro="0" buildNumber="1" os="1" xmlVersion="1.2" application="Hancom Office Hangul" appVersion="9, 1, 1, 5656 WIN32LEWindows_Unknown_Version"/>',
    'settings.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><ha:HWPApplicationSetting xmlns:ha="' + NS + 'app"><ha:CaretPosition listIDRef="0" paraIDRef="0" pos="0"/></ha:HWPApplicationSetting>',
    'META-INF/container.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><ocf:container xmlns:ocf="urn:oasis:names:tc:opendocument:xmlns:container"><ocf:rootfiles><ocf:rootfile full-path="Contents/content.hpf" media-type="application/hwpml-package+xml"/></ocf:rootfiles></ocf:container>',
    'META-INF/manifest.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><odf:manifest xmlns:odf="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"/>',
    'Contents/content.hpf': '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><opf:package xmlns:opf="http://www.idpf.org/2007/opf/" version="" unique-identifier="" id=""><opf:metadata><opf:title>회의록</opf:title><opf:language>ko</opf:language></opf:metadata><opf:manifest><opf:item id="header" href="Contents/header.xml" media-type="application/xml"/><opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/><opf:item id="settings" href="settings.xml" media-type="application/xml"/></opf:manifest><opf:spine><opf:itemref idref="header" linear="yes"/><opf:itemref idref="section0" linear="yes"/></opf:spine></opf:package>',
}


def template(given):
    spots = [given] if given else [str(HERE / 'template')] + glob.glob(os.path.expanduser('~/.claude/**/meetingminutes/reference'), recursive=True)
    for d in map(Path, spots):
        if (d / 'mm_builder.py').exists():
            return d
    raise SystemExit('회의록 양식 폴더를 찾지 못했습니다. --template 으로 알려 주세요.')


def segments(text):
    """'**핵심**'으로 감싼 곳만 파란색으로 한다."""
    return [(t, i % 2 == 1) for i, t in enumerate(text.split('**')) if t]


def make(m, folder, out):
    sys.path.insert(0, str(folder))
    from mm_builder import MeetingMinutesBuilder
    src = folder / 'template_sample'
    b = MeetingMinutesBuilder(str(src / 'section0.xml'), str(src / 'header.xml'))
    for (c, r), k in {(1, 3): '사업명', (5, 3): '부서', (1, 4): '일시', (5, 4): '장소', (11, 4): '기록자'}.items():
        b.set_cell_text(c, r, m.get(k) or '확인필요')
    left, right = m.get('참석자_발주처', []), m.get('참석자_수행사', [])
    if max(len(left), len(right)) > 5:
        raise SystemExit('양식의 참석자 칸은 한쪽에 5명까지입니다.')
    for i in range(5):                                  # 빈칸도 지워 견본의 이름이 남지 않게 한다
        for people, cols in ((left, (1, 2, 4)), (right, (7, 10, 12))):
            for c, v in zip(cols, people[i] if i < len(people) else ('', '', '')):
                b.set_cell_text(c, 6 + i, v)
    kinds = {'▢': lambda t: b.make_heading(t.replace('**', '')), '◦': lambda t: b.make_bullet(segments(t)),
             '-': lambda t: b.make_dash(segments(t)), '→': lambda t: b.make_arrow(segments(t))}
    body = []
    for line in m['내용']:
        mark, text = line.split(' ', 1)
        body.append(kinds[mark](text) if mark in kinds else b.make_numbered(mark, text.replace('**', '')))
    b.build_body(m['제목'], body)
    tmp = [out.with_suffix('.s.tmp'), out.with_suffix('.h.tmp')]
    b.write(str(tmp[0]), str(tmp[1]))
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('mimetype', 'application/hwp+zip', zipfile.ZIP_STORED)
        for n, v in SHELL.items():
            z.writestr(n, v)
        z.write(tmp[1], 'Contents/header.xml')
        z.write(tmp[0], 'Contents/section0.xml')
    for t in tmp:
        t.unlink()
    print(out)


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('file')
    a.add_argument('--template')
    x = a.parse_args()
    f = Path(x.file)
    make(json.loads(f.read_text(encoding='utf-8')), template(x.template), f.with_name(f.stem + '_회의록.hwpx'))
