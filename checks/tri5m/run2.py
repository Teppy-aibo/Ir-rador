import numpy as np, big5, tri2
def run(code,d,open_end=False,tf=5,**kw):
    p={**tri2.P,**kw}
    g=big5.df[(big5.df.code==code)&(big5.df.d==d)]
    if len(g)<50: return []
    a=big5.bars5(g) if tf==5 else g.reset_index(drop=True)
    prev=big5.df[(big5.df.code==code)&(big5.df.d<d)]; pdays=sorted(prev.d.unique())
    pp=prev[prev.d==pdays[-1]] if pdays else None
    rng=np.median((big5.bars5(pp) if tf==5 else pp).eval('h-l')) if pdays else np.median((a.h-a.l)[:12])
    segs=[a] if tf==5 else [a[a.t<'11:31'].reset_index(drop=True),a[a.t>='12:30'].reset_index(drop=True)]
    out=[]
    for s in segs:
        if len(s)<20: continue
        out+=tri2.scan(list(s.t),s.h.to_numpy(),s.l.to_numpy(),s.c.to_numpy(),rng*p['mult'],p,open_end)
    for e in out: e['rng']=rng
    return out
if __name__=='__main__':
    import sys
    for e in run(sys.argv[1],sys.argv[2],open_end=True): print(e['入り'],e['向き'],e['入り値'],e['上の辺'],e['下の辺'])
