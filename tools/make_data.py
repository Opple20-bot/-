"""Merge parsed blocks + stories + study plan into app data."""
import json, re, sys, shutil, os
src, stories_f, outdir, only = sys.argv[1], sys.argv[2], sys.argv[3], (sys.argv[4].split(',') if len(sys.argv)>4 and sys.argv[4] else None)
blocks={b['id']:b for b in json.load(open(src))}
stories=json.load(open(stories_f))

def ymd(md):
    m,d=[int(x) for x in md.strip('.').split('.')[:2]]
    y=2026 if m==12 else 2027
    return f"{y:04d}-{m:02d}-{d:02d}"

# plan: stories are in study order
plan=[]
two=[s for s in stories if '★★ 목차' in s['when']]
three=[s for s in stories if '★★ 목차' not in s['when']]
for s in three:
    m=re.match(r'(\d)주차 (\d)일째 · ([\d.]+)\.\(',s['when'])
    plan.append(dict(id=s['id'],week=int(m.group(1)),date=ymd(m.group(3)),phase='★★★'))
# ★★ 51 blocks in week 5 (1.11.~1.17.): source gives the order only, not a day; spread 7,7,7,7,7,8,8
days=['2027-01-11','2027-01-12','2027-01-13','2027-01-14','2027-01-15','2027-01-16','2027-01-17']
sizes=[7,7,7,7,7,8,8]; k=0
for d,n in zip(days,sizes):
    for s in two[k:k+n]: plan.append(dict(id=s['id'],week=5,date=d,phase='★★',assumed=True))
    k+=n
assert len(plan)==100, len(plan)
for i,p in enumerate(plan): p['seq']=i+1

def strip(t): return re.sub(r'==','',t)
out=[]
os.makedirs(os.path.join(outdir,'img'),exist_ok=True)
for p in plan:
    b=blocks[p['id']]; s=next(x for x in stories if x['id']==p['id'])
    e=dict(id=b['id'],title=b['title'] or s['title'],stars=b['stars'],kind=b['kind'],points=b['points'],plan=p)
    if only and b['id'] not in only:
        e['pending']=True; out.append(e); continue
    outline=[dict(level=1 if n['t']=='h1' else 2,text=n['text']) for n in b['body'] if n['t'] in('h1','h2')]
    kw=[]; sec=''
    for n in b['body']:
        if n['t'] in('h1','h2'): sec=n['text'] if n['t']=='h2' else sec
        texts=[]
        if n['t'] in('b','n'): texts=[n.get('label','')+' '+n['text']]
        if n['t']=='table': texts=[c for r in n['rows'][1:] for c in r]
        for t in texts:
            for m in re.finditer(r'==(.+?)==',t): kw.append(m.group(1))
    tips=[n['text'] for n in b['body'] if n['t']=='note' and n['kind']=='TIP']
    concl=[]; inc=False
    for n in b['body']:
        if n['t']=='h1': inc=n['text'].startswith('3.') or '결론' in n['text']
        elif inc and n['t']=='b': concl.append(dict(label=n['label'],text=n['text']))
    for n in b['body']:
        if n['t']=='fig':
            safe=n['img'].replace('논','non')  # 웹 경로는 영문·숫자만
            shutil.copy(os.path.join(os.path.dirname(src),'img',n['img']),os.path.join(outdir,'img',safe))
            n['img']=safe
    e.update(trigger=b['trigger'],question=b['question'],basis=b['basis'],practical=b['practical'],parent=b['parent'],
             answerMeta=b['answerMeta'],outline=outline,keywords=kw,tips=tips,conclusion=concl,body=b['body'],
             story=dict(core=s['core'],analogy=s['analogy'],steps=s['steps'],quiz=s['quiz']))
    out.append(e)
json.dump(dict(version='4.4',source='도시계획기술사 141회 이슈노트 통합본(2026.12.13., 4.4차) · 공부 순서판(2026.12.14.)',
               exam='2027-01-30',blocks=out),open(os.path.join(outdir,'blocks.json'),'w'),ensure_ascii=False,separators=(',',':'))
print(len(out), sum(1 for e in out if not e.get('pending')))
