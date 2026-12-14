import re, pickle, sys
sys.path.insert(0, __file__.rsplit('/',1)[0])
from parse import markup
def C(c): return '%06x'%c

def first(r): 
    cs=[c for c in r['chars'] if c[0].strip()]
    return cs[0] if cs else None

def classify(r):
    t=r['text'].strip(); f=first(r)
    if not f: return 'empty'
    sz=round(f[2],1); col=C(f[3])
    if re.match(r'^-\s*\d+\s*-$',t) and sz<=7.2: return 'footer'
    if t.startswith('문제 N') and col=='ffffff': return 'qhead'
    if sz==12.0 and col=='111111': return 'question'
    if t.startswith('출제 근거'): return 'basis'
    if t.startswith('실전형') and sz<8: return 'practical'
    if t.replace(' ','').startswith('모범답안'): return 'answerhead'
    if t.startswith('본문 줄 기준'): return 'meta'
    if sz>=10.5 and col=='111111' and re.match(r'^\d+\.',t): return 'h1'
    if col=='1f4e9d' and sz>=9.9 and re.match(r'^\d+\)',t): return 'h2'
    if t.startswith('ㅇ') and sz<9: return 'bullet'
    if sz<=7.1 and (t.startswith('참고') or t.startswith('풀이') or t.startswith('TIP') ): return 'note'
    if t.startswith('장 체계도'): return 'chapter'
    return 'other'

def block_split(items):
    blocks=[]; cur=None
    for it in items:
        if it['kind']=='row':
            k=classify(it['row'])
            it['k']=k
            if k=='qhead':
                cur=dict(head=it['row']['text'], items=[]); blocks.append(cur); continue
            if k=='chapter': cur=None; continue
        else: it['k']='table'
        if cur is not None: cur['items'].append(it)
    return blocks
