import pymupdf as fitz, re, json, sys
def extract(pdf):
    d=fitz.open(pdf); out=[]
    for i,p in enumerate(d):
        if '이해용 해설' not in p.get_text(): continue
        lines=[]
        for b in p.get_text('dict')['blocks']:
            for l in b.get('lines',[]):
                t=''.join(s['text'] for s in l['spans'])
                lines.append((l['bbox'][1],l['bbox'][0],t,l['spans']))
        lines.sort()
        st=dict(page=i+1,secs={})
        cur=None
        for y,x,t,sp in lines:
            ts=t.strip()
            if not ts or re.match(r'^-\s*\d+\s*-$',ts) or ts.startswith('이해용 해설'): continue
            m=re.match(r'^(N\d+(?:-\d+|-논)?)\s*(.*)$',ts)
            if m and 'id' not in st and sp[0]['size']>10 and y<80: st['id']=m.group(1); st['title']=m.group(2).strip(); continue
            if re.search(r'\d주차',ts) and 'when' not in st and y<80: st['when']=ts; continue
            if ts in('📌','🏠','❓'): continue
            if ts=='한 줄 핵심': cur='core'; st['secs'][cur]=[]; continue
            if ts=='비유': cur='analogy'; st['secs'][cur]=[]; continue
            if ts=='확인 질문': cur='quiz'; st['secs'][cur]=[]; continue
            m=re.match(r'^([①②③④])\s*(왜 나왔나|무엇이 바뀌었나|남은 걱정|내 생각)\s*(.*)$',ts)
            if m:
                cur='s'+'①②③④'.index(m.group(1)).__str__(); st['secs'][cur]=[]
                st.setdefault('heads',{})[cur]=dict(title=m.group(2),part=m.group(3).strip()); continue
            if re.match(r'^(외우는 )?고리 ',ts) and sp[0]['color']==0xfcd34d:
                st.setdefault('heads',{}).setdefault(cur,{})['hook']=ts; continue
            if cur is None: continue
            st['secs'][cur].append(dict(x=x,t=ts,small=sp[0]['size']<9))
        # join lines into paragraphs: new paragraph when line starts with '·' or '답 :' 
        res=dict(id=st['id'],title=st['title'],when=st.get('when',''),page=st['page'])
        def paras(ls):
            ps=[]
            for l in ls:
                if not ps or l['t'].startswith('·') or l['t'].startswith('답 :') or (l['small'] != ps[-1]['small']):
                    ps.append(dict(t=l['t'],small=l['small']))
                else:
                    a=ps[-1]['t']; ps[-1]['t']=a+('' if a.endswith(('·','(')) else ' ')+l['t']
            return ps
        res['core']=' '.join(p['t'] for p in paras(st['secs'].get('core',[])))
        res['analogy']=' '.join(p['t'] for p in paras(st['secs'].get('analogy',[])))
        res['steps']=[]
        for k in ('s0','s1','s2','s3'):
            h=st.get('heads',{}).get(k,{})
            ps=paras(st['secs'].get(k,[]))
            res['steps'].append(dict(title=h.get('title',''),part=h.get('part',''),hook=h.get('hook',''),lines=[p['t'] for p in ps]))
        q=paras(st['secs'].get('quiz',[]))
        res['quiz']=dict(q=' '.join(p['t'] for p in q if not p['t'].startswith('답 :')),
                         a=' '.join(p['t'][3:].strip() for p in q if p['t'].startswith('답 :')))
        out.append(res)
    return out
if __name__=='__main__':
    r=extract(sys.argv[1]); json.dump(r,open(sys.argv[2],'w'),ensure_ascii=False,indent=1)
    print(len(r))
