import pymupdf as fitz, sys, re, json
sys.path.insert(0, __file__.rsplit('/',1)[0])
from hl import page_lines

def C(c): return '%06x'%c
def markup(chars):
    out='';h=False
    for c in chars:
        if c[1] and not h and c[0].strip(): out+='=='; h=True
        elif not c[1] and h and c[0].strip(): out+='=='; h=False
        out+=c[0]
    if h: out+='=='
    out=re.sub(r'\s+',' ',out)
    out=re.sub(r'==(\s*)==','\\1',out)
    out=re.sub(r'(\s+)==$', '==', out)
    return out.strip()

def rows_of(lines):
    lines=sorted(lines,key=lambda l:(l['bbox'][1]))
    rows=[]
    for l in lines:
        cy=(l['bbox'][1]+l['bbox'][3])/2
        for r in rows:
            if abs(r['cy']-cy)<3.2:
                r['lines'].append(l); break
        else: rows.append(dict(cy=cy,lines=[l]))
    for r in rows:
        r['lines'].sort(key=lambda l:l['bbox'][0])
        r['chars']=[c for l in r['lines'] for c in l['chars']]
        xs=[l['bbox'] for l in r['lines']]
        r['bbox']=(min(b[0] for b in xs),min(b[1] for b in xs),max(b[2] for b in xs),max(b[3] for b in xs))
        r['x']=r['bbox'][0]
        r['text']=''.join(c[0] for c in r['chars'])
    rows.sort(key=lambda r:r['cy'])
    return rows

def table_of(p, t, lines):
    rb=[r.bbox for r in t.rows]
    hdr=[c for c in t.rows[0].cells]
    hx=t.extract()[0]
    colx=[c[0] for c,tx in zip(hdr,hx) if c and tx and tx.strip()] or [c[0] for c in hdr if c]
    grid=[[[] for _ in colx] for _ in rb]
    for l in lines:
        ly=(l['bbox'][1]+l['bbox'][3])/2
        for k,ch in enumerate(l['chars']):
            x0,y0,x1,y1=ch[4]; cx=(x0+x1)/2; cy=ly
            ri=next((i for i,b in enumerate(rb) if b[1]-1<=cy<=b[3]+1),None)
            if ri is None: continue
            ci=max([i for i,x in enumerate(colx) if cx>=x-1] or [0])
            grid[ri][ci].append((ch,cy,l['bbox'][0],k))
    # 2-column tables whose content sits in column 0: per-line assignment by x cluster
    nonempty=[row for row in grid[1:] if any(row)]
    if len(colx)==2 and sum(1 for row in nonempty if row[0] and not row[1])>=max(1,len(nonempty)//2):
        grid=[[[] for _ in colx] for _ in rb]
        def lx(l):
            for c in l['chars']:
                if c[0].strip(): return c[4][0]
            return 1e9
        body=[l for l in lines if next((i for i,b in enumerate(rb) if b[1]-1<=(l['bbox'][1]+l['bbox'][3])/2<=b[3]+1),0)>0]
        byrow={}
        for l in lines:
            ly=(l['bbox'][1]+l['bbox'][3])/2
            ri=next((i for i,b in enumerate(rb) if b[1]-1<=ly<=b[3]+1),None)
            if ri is None or not any(c[0].strip() for c in l['chars']): continue
            byrow.setdefault(ri,[]).append(l)
        for ri,ls in byrow.items():
            if ri==0:
                for l in ls:
                    ly=(l['bbox'][1]+l['bbox'][3])/2
                    for k,ch in enumerate(l['chars']):
                        grid[0][0 if (ch[4][0]+ch[4][2])/2<colx[1] else 1].append((ch,ly,l['bbox'][0],k))
                continue
            first_line=min(ls,key=lx)
            fy=(first_line['bbox'][1]+first_line['bbox'][3])/2
            for l in ls:
                ly=(l['bbox'][1]+l['bbox'][3])/2
                cs=l['chars']
                if l is first_line:
                    nz=[i for i,c in enumerate(cs) if c[0].strip()]
                    cut=None
                    if len(ls)==1 or all(abs(((o['bbox'][1]+o['bbox'][3])/2)-fy)>3 for o in ls if o is not l):
                        for x,y in zip(nz,nz[1:]):
                            if cs[y][4][0]-cs[x][4][2]>7: cut=y; break
                    for k,ch in enumerate(cs):
                        ci=0 if cut is None or k<cut else 1
                        grid[ri][ci].append((ch,ly,l['bbox'][0],k))
                else:
                    for k,ch in enumerate(cs): grid[ri][1].append((ch,ly,l['bbox'][0],k))
    out=[]
    for row in grid:
        cells=[]
        for cell in row:
            # sort by line then x
            cell.sort(key=lambda z:(round(z[1]/3),z[2],z[3]))
            cells.append(markup([z[0] for z in cell]))
        out.append(cells)
    return out

def in_box(b, bb, pad=1):
    cx=(b[0]+b[2])/2; cy=(b[1]+b[3])/2
    return bb[0]-pad<=cx<=bb[2]+pad and bb[1]-pad<=cy<=bb[3]+pad

def parse(pdf, out_img_dir=None):
    d=fitz.open(pdf)
    items=[]  # flat stream of (page, kind, data)
    for pno,p in enumerate(d):
        if pno<5: continue
        lines=page_lines(p)
        try: tabs=p.find_tables().tables
        except Exception: tabs=[]
        used=set()
        tlist=[]
        for t in tabs:
            def cellish(l):
                cs=[c for c in l['chars'] if c[0].strip()]
                return cs and 8.6<=cs[0][2]<=9.3
            inb=[l for l in lines if in_box(l['bbox'],t.bbox)]
            qbox=any(c[0].strip() and c[2]<8.5 for l in inb for c in l['chars'][:1]) and any('출제 원인' in ''.join(c[0] for c in l['chars']) for l in inb)
            tl=inb if qbox else [l for l in inb if cellish(l)]
            for l in tl: used.add(id(l))
            tlist.append(dict(y=t.bbox[1], bbox=t.bbox, kind='table', rows=table_of(p,t,tl)))
        rest=[l for l in lines if id(l) not in used]
        rows=rows_of(rest)
        stream=[dict(y=r['bbox'][1],kind='row',row=r) for r in rows]+tlist
        stream.sort(key=lambda z:z['y'])
        for s in stream: s['page']=pno; items.append(s)
    return d, items
