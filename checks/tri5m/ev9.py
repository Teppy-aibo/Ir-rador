import ev8, v2, itertools
from ev import tm
def same_start(a,b,tol=20): return all(abs(tm(a[k])-tm(b[k]))<=tol for k in ['u0','l0'])
MISS=[(r.code,r.date,dict(u0=r['上の線の起点'],l0=r['下の線の起点'])) for _,r in ev8.MISS.iterrows()]
def mk(ms=None,**kw):
    def fn(c,d):
        A=v2.seg_run(c,d,'whole',**kw)
        B=v2.seg_run(c,d,'split',**{**kw,'mult':ms}) if ms else []
        out=list(A); ta=v2.tris_of(A)
        for e in B:
            t=v2.tri_of(e)
            if not any(ev8.same(t,x) for x in ta): out.append(e); ta.append(t)
        return out
    return fn
def full(fn):
    keep={'○':0,'△':0,'×':0}; extra=0; found=[]
    days={(c,d) for c,d in ev8.OX[['code','date']].itertuples(index=False)}|{(c,d) for c,d,_ in MISS}
    for c,d in sorted(days):
        new=ev8.tris(c,d,fn); old=ev8.OLD.get((c,d)) or ev8.tris(c,d,lambda c,d:ev8.run2.run(c,d,open_end=True))
        g=ev8.OX[(ev8.OX.code==c)&(ev8.OX.date==d)]
        for _,r in g.iterrows():
            keep[r['mark']]+=any(ev8.same(old[int(r.no)-1],x) for x in new)
        ms=[m for cc,dd,m in MISS if cc==c and dd==d]
        for m in ms: found.append(any(same_start(m,x) for x in new))
        for x in new:
            if not any(ev8.same(o,x) for o in old) and not any(same_start(m,x) for m in ms): extra+=1
    return f"○{keep['○']}/32 △{keep['△']}/3 ×{keep['×']}/5 見落とし{sum(found)}/13 余計+{extra}", found
if __name__=='__main__':
    for name,kw in [('今の版',{}),('抜けて戻る6本',dict(fail=6)),('抜けて戻る3本',dict(fail=3)),('ウェッジ0.05',dict(wedge=0.05)),('ウェッジ0.1',dict(wedge=0.1)),
                    ('後場1.5',dict(ms=1.5)),('後場1.0',dict(ms=1.0)),('全部',dict(fail=6,wedge=0.05,ms=1.5))]:
        s,f=full(mk(**kw)); print(name,s,''.join('o' if x else '.' for x in f))
