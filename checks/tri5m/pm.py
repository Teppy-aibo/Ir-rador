# 後場用の引き方: 12:00以降の5分足だけ、山谷の幅=前日後場の5分足値幅の中央値×1.0、8本→6本以上。青い線10個中6個の起点が一致(12/23)
import numpy as np, pandas as pd, big5, tri2, itertools
from ev import tm
EX=[('6857','20261112','12:35','12:50'),('6857','20261113','12:35','12:35'),('6857','20261117','12:35','13:00'),('6857','20261119','13:30','12:35'),
('6857','20261130','12:35','12:30'),('6857','20261209','11:30','12:55'),('8035','20261117','12:40','13:05'),('8035','20261130','12:35','11:15'),
('8035','20261201','12:30','13:35'),('8035','20261217','11:15','12:35')]
def pm(c,d,mult,src='prevpm',back=0,**kw):
    p={**tri2.P,**kw,'mult':mult}
    g=big5.df[(big5.df.code==c)&(big5.df.d==d)]
    if len(g)<50: return []
    a=big5.bars5(g)
    days=sorted(big5.df[big5.df.code==c].d.unique()); i=days.index(d)
    if i==0: return []
    pa=big5.bars5(big5.df[(big5.df.code==c)&(big5.df.d==days[i-1])])
    rng=np.median((pa[pa.t>'12:30'].eval('h-l')).to_numpy()) if src=='prevpm' else np.median(pa.eval('h-l').to_numpy())
    s=a[a.t>='12:00'] if not back else a.iloc[max(0,(a.t<'12:00').sum()-back):]
    s=s.reset_index(drop=True)
    return tri2.scan(list(s.t),s.h.to_numpy(),s.l.to_numpy(),s.c.to_numpy(),rng*p['mult'],p,True)
def ok(e,u0,l0,tol=15): return abs(tm(e['上の辺'][0])-tm(u0))<=tol and abs(tm(e['下の辺'][0])-tm(l0))<=tol
def evalp(**kw):
    hits=[any(ok(e,u0,l0) for e in pm(c,d,**kw)) for c,d,u0,l0 in EX]
    dens=[]; 
    for c in ['6857','8035','6920','4062']:
        for d in sorted(big5.df[big5.df.code==c].d.unique())[1:]: dens.append(len(pm(c,d,**kw)))
    return sum(hits),''.join('o' if h else '.' for h in hits),np.mean(dens)
if __name__=='__main__':
    for mult,src,back,mins,tolc in itertools.product([0.6,0.8,1.0,1.3,1.6,2.0],['prevpm','prevall'],[0,12],[6,8],[0.3,0.5]):
        h,s,dn=evalp(mult=mult,src=src,back=back,mins=mins,tolc=tolc)
        if h>=4: print(mult,src,back,mins,tolc,h,s,round(dn,2))
