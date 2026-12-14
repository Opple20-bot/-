import pymupdf as fitz, sys
Z=3
def yellow(c): r,g,b=c[:3]; return r>235 and g>200 and b<210 and r-b>40
def page_lines(p):
    pix=p.get_pixmap(matrix=fitz.Matrix(Z,Z))
    W,H=pix.width,pix.height
    def isy(x,y):
        x=min(max(int(x*Z),0),W-1);y=min(max(int(y*Z),0),H-1)
        return yellow(pix.pixel(x,y))
    lines=[]
    for b in p.get_text('rawdict')['blocks']:
        for l in b.get('lines',[]):
            segs=[]
            for sp in l['spans']:
                x0,y0,x1,y1=sp['bbox']
                yl=wh=0
                x=x0+0.3
                while x<x1-0.3:
                    for fy in (0.45,0.55,0.65,0.72):
                        xx=min(max(int(x*Z),0),W-1);yy=min(max(int((y0+(y1-y0)*fy)*Z),0),H-1)
                        c=pix.pixel(xx,yy)
                        if yellow(c): yl+=1
                        elif min(c[:3])>235: wh+=1
                    x+=0.7
                hl = (yl+wh)>0 and yl/(yl+wh)>0.5
                for ch in sp['chars']:
                    segs.append((ch['c'], hl, sp['size'], sp['color'], ch['bbox']))
            if segs: lines.append(dict(bbox=l['bbox'],chars=segs))
    return lines
if __name__=='__main__':
    d=fitz.open(sys.argv[1])
    for L in page_lines(d[int(sys.argv[2])]):
        out='';h=False
        for c,y,*_ in L['chars']:
            if y and not h: out+='=='
            if not y and h: out+='=='
            h=y; out+=c
        if h: out+='=='
        print(out)
