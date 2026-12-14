import sys, re, json, os, pickle
sys.path.insert(0, __file__.rsplit('/',1)[0])
import pymupdf as fitz
import blocks as B
C=B.C
BLUE='1f4e9d'

def seg_markup(chars):
    """chars -> text with ==hl== and 〔tag〕 for small inline tags"""
    segs=[]  # [kind, text] kind: 'n','h','t'
    for c in chars:
        ch,hl,sz=c[0],c[1],round(c[2],1)
        if not ch.strip():
            if segs: segs[-1][1]+=' '
            continue
        k='t' if sz<=7.1 else ('h' if hl else 'n')
        if segs and segs[-1][0]==k: segs[-1][1]+=ch
        else: segs.append([k,ch])
    out=''
    for k,t in segs:
        t=re.sub(r'\s+',' ',t)
        core=t.strip(); trail=' ' if t.endswith(' ') else ''
        if not core: out+=trail; continue
        if k=='h': out+='=='+core+'=='+trail
        elif k=='t': out=out.rstrip()+(' ' if out else '')+'〔'+core+'〕 '
        else: out+=t
    return re.sub(r'\s+',' ',out).strip()

def nonsp(chars): return [c for c in chars if c[0].strip()]

def split_label(chars, skip):
    """skip leading marker chars count; label = following blue size>=9.4 chars"""
    cs=chars[:]
    # drop marker
    i=0; n=0
    while i<len(cs) and n<skip:
        if cs[i][0].strip(): n+=1
        i+=1
    cs=cs[i:]
    lab=[]; j=0
    while j<len(cs) and (not cs[j][0].strip() or (C(cs[j][3])==BLUE and cs[j][2]>=9.3)):
        lab.append(cs[j]); j+=1
    label=''.join(c[0] for c in lab).strip()
    return label, cs[j:] if label else cs

def note_split(chars):
    cs=nonsp(chars)
    # tag = leading run of size<=7.1 chars (same span color)
    i=0
    tagc=[]
    for k,c in enumerate(chars):
        if not c[0].strip(): 
            if tagc: tagc.append(c)
            continue
        if c[2]<=7.1: tagc.append(c)
        else: break
    else: k=len(chars)
    tag=re.sub(r'\s+',' ',''.join(c[0] for c in tagc).strip())
    m=re.match(r'^(TIP \S+|참고|풀이|\S+)\s*(.*)$',tag)
    main,sub=m.group(1),m.group(2).strip()
    return main, sub, chars[k:]

def kv_split(row, boundary):
    cs=[c for c in row['chars'] if c[0].strip()]
    if not cs: return '',''
    if cs[0][4][0] > boundary-2:  # continuation line (content column only)
        return '', seg_markup(row['chars'])
    for i in range(len(cs)-1):
        if cs[i+1][4][0]-cs[i][4][2] > 7:
            cut=cs[i][4][2]
            lab=[c for c in row['chars'] if c[4][0] < cut+0.5]
            rest=[c for c in row['chars'] if c[4][0] >= cut+0.5]
            return seg_markup(lab), seg_markup(rest)
    return seg_markup(row['chars']), ''

def contents_titles(txt):
    T={}
    for line in open(txt,encoding='utf-8'):
        m=re.match(r'^\s*(N\d+(?:-\d+|-논)?)\s{2,}(.+?)\s{2,}(★+)\s+(논술|용어)\s*(\d+)점\s+(\d+)\s*$',line)
        if m and m.group(1) not in T:
            T[m.group(1)]=dict(title=m.group(2).strip(),stars=len(m.group(3)),kind=m.group(4),points=int(m.group(5)),page=int(m.group(6)))
    return T

def build(pdf, items_pkl, txt, imgdir, only=None):
    items=pickle.load(open(items_pkl,'rb'))
    doc=fitz.open(pdf)
    titles=contents_titles(txt)
    bl=B.block_split(items)
    res=[]
    for b in bl:
        m=re.match(r'문제 (N[\d]+(?:-\d+|-논)?)(.*?)(★+)(논술|용어)\s*(\d+)점',b['head'])
        bid=m.group(1)
        if only and bid not in only: continue
        meta=titles.get(bid,{})
        blk=dict(id=bid, title=meta.get('title',''), stars=len(m.group(3)), kind=m.group(4), points=int(m.group(5)),
                 trigger=m.group(2).strip(), question='', basis='', practical='', parent='', answerMeta='', body=[], figs=0)
        body=blk['body']
        stage='q'
        last=None  # last text node for continuation
        run=[]     # pending 'other' rows forming a figure
        kv=None
        def close_kv(kv):
            if not kv or not kv.get('raw'): return
            # content column x = min x of right part among rows with a gap split
            def split(r):
                cs=[c for c in r['chars'] if c[0].strip()]
                for i in range(len(cs)-1):
                    if cs[i+1][4][0]-cs[i][4][2] > 7: return cs[i][4][2], cs[i+1][4][0]
                return None
            sx=[split(r)[1] for y,r in kv['raw'] if split(r)]
            cx=min(sx) if sx else kv['bound']+25
            parts=[]
            for y,r in kv['raw']:
                cs=[c for c in r['chars'] if c[0].strip()]
                sp=split(r)
                if cs[0][4][0] >= cx-3: parts.append((y,'',seg_markup(r['chars'])))
                elif sp and sp[1] >= cx-3:
                    parts.append((y,seg_markup([c for c in r['chars'] if c[4][0]<sp[0]+0.5]),seg_markup([c for c in r['chars'] if c[4][0]>=sp[0]+0.5])))
                else: parts.append((y,seg_markup(r['chars']),''))
            labs=[(y,a) for y,a,c in parts if a]
            rows=[[a,[]] for y,a in labs]
            for y,a,c in parts:
                if not c: continue
                if a: rows[labs.index((y,a))][1].append((y,c)); continue
                if not labs: continue
                j=min(range(len(labs)),key=lambda j:abs(labs[j][0]-y))
                rows[j][1].append((y,c))
            # merge label-only fragments with no content into neighbour label (multi-line labels)
            out=[]
            for a,cl in rows:
                cl.sort()
                out.append([a,' '.join(c for y,c in cl)])
            kv['rows'].extend(out)
            kv['raw']=[]
        def flush_fig():
            nonlocal run
            if not run: return
            rs=[r for r in run]
            pg=rs[0]['page']
            # split by page
            groups={}
            for it in rs: groups.setdefault(it['page'],[]).append(it['row'])
            for pg,rows in groups.items():
                x0=min(r['bbox'][0] for r in rows);y0=min(r['bbox'][1] for r in rows)
                x1=max(r['bbox'][2] for r in rows);y1=max(r['bbox'][3] for r in rows)
                caption=''
                for r in rows:
                    if r['text'].strip().startswith('도식'): caption=r['text'].strip()
                textrows=[seg_markup(r['chars']) for r in rows if not r['text'].strip().startswith('도식')]
                rect=fitz.Rect(max(x0-8,36),y0-6,min(x1+8,560),y1+6)
                # widen to page content width for consistency
                rect.x0=min(rect.x0,60); rect.x1=max(rect.x1,540)
                blk['figs']+=1
                name=f"{bid}_{blk['figs']}.png"
                if imgdir:
                    pix=doc[pg].get_pixmap(matrix=fitz.Matrix(2.2,2.2),clip=rect)
                    pix.save(os.path.join(imgdir,name))
                body.append(dict(t='fig',img=name,caption=re.sub(r'\s+',' ',caption),text=textrows))
            run=[]
        for it in b['items']:
            k=it['k']
            if k=='footer' or k=='empty': continue
            if k=='table':
                if stage!='a': continue
                flush_fig(); close_kv(kv); kv=None
                rows=[r for r in it['rows'] if any(c.strip() for c in r)]
                if not rows: continue
                body.append(dict(t='table',rows=rows)); last=None; continue
            r=it['row']; t=r['text'].strip(); f=B.first(r)
            sz=round(f[2],1); col=C(f[3])
            if stage=='q':
                if k=='question': blk['question']+=(' ' if blk['question'] else '')+re.sub(r'\s+',' ',t)
                elif k=='basis': blk['basis']=re.sub(r'\s+',' ',t[len('출제 근거'):]).strip()
                elif k=='practical': blk['practical']=re.sub(r'\s+',' ',t[len('실전형'):]).strip()
                elif t.startswith('상위 논술'): blk['parent']=re.sub(r'\s+',' ',t[len('상위 논술'):]).strip()
                elif k=='answerhead':
                    blk['answerMeta']=re.sub(r'\s+',' ',t.replace('모범답안','',1)).strip(); stage='a'
                continue
            # answer stage
            if k=='h1':
                flush_fig(); close_kv(kv); kv=None; body.append(dict(t='h1',text=re.sub(r'\s+',' ',t))); last=None; continue
            if k=='h2':
                flush_fig(); close_kv(kv); kv=None; body.append(dict(t='h2',text=re.sub(r'\s+',' ',t))); last=None; continue
            if k=='bullet':
                flush_fig(); close_kv(kv); kv=None
                lab,rest=split_label(r['chars'],1)
                node=dict(t='b',label=lab,text=seg_markup(rest)); body.append(node); last=node; continue
            if re.match(r'^[①-⑳]',t) and col==BLUE and sz>=9.4:
                flush_fig(); close_kv(kv); kv=None
                lab,rest=split_label(r['chars'],1)
                node=dict(t='n',num=t[0],label=lab,text=seg_markup(rest)); body.append(node); last=node; continue
            if k=='note':
                flush_fig(); close_kv(kv); kv=None
                tag,sub,rest=note_split(r['chars'])
                kind='TIP' if tag.startswith('TIP') else tag[:2]
                node=dict(t='note',kind=kind,tag=tag,sub=sub,text=seg_markup(rest)); body.append(node); last=node; continue
            # continuation
            if last is not None and r['x']<100 and not run and (
                (last['t'] in ('b','n') and sz>=9.9 and col=='151515') or
                (last['t']=='note' and sz<9.5 and col in ('5e6873','262c33','2b3138'))):
                last['text']=(last['text']+' '+seg_markup(r['chars'])).strip()
                last['text']=re.sub(r'==\s*==','',last['text']) if False else last['text']
                continue
            # kv table without borders
            if sz==9.0 and col=='151515':
                cs=[c for c in r['chars'] if c[0].strip()]
                if kv is None:
                    gaps=[(cs[i+1][4][0]-cs[i][4][2],i) for i in range(len(cs)-1)]
                    g0=max(gaps)[1] if gaps else 0
                    hw=''.join(c[0] for c in cs[:g0+1])
                    if gaps and max(gaps)[0]>7 and hw in ('구분','기준','단계','항목','유형','종류','요소','대상','시기','지표','계획','수단','방식'):
                        flush_fig()
                        g,i=max(gaps)
                        cut=cs[i][4][2]
                        h1=seg_markup([c for c in r['chars'] if c[4][0]<cut+0.5]); h2=seg_markup([c for c in r['chars'] if c[4][0]>=cut+0.5])
                        kv=dict(t='table',rows=[[h1,h2]],bound=cs[i+1][4][0]-25,raw=[])
                        body.append(kv); last=None; continue
                else:
                    kv['raw'].append((r['cy'],r))
                    continue
            last=None; close_kv(kv); kv=None
            run.append(it)
        flush_fig(); close_kv(kv)
        for n in body: n.pop('bound',None); n.pop('raw',None)
        res.append(blk)
    return res

def norm_hl(s):
    parts=s.split('==')
    if len(parts)%2==0: return s  # unbalanced; leave
    out=''
    for i,p in enumerate(parts):
        if i%2==1:
            core=p.strip()
            lead=' ' if p[:1].isspace() else ''
            trail=' ' if p[-1:].isspace() else ''
            out+=(lead+'=='+core+'=='+trail) if core else p
        else: out+=p
    return re.sub(r'\s+',' ',out).strip()

def finalize(blocks):
    for b in blocks:
        for n in b['body']:
            if n['t']=='table': n['rows']=[[norm_hl(c) for c in r] for r in n['rows']]
            for k in ('text','label'):
                if isinstance(n.get(k),str): n[k]=norm_hl(n[k])
    return blocks
