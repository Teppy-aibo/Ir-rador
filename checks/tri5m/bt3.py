import numpy as np, pandas as pd, tri2
B=pd.read_csv('/tmp/tri/b5_all.csv',dtype={'code':str,'d':str})
codes=['6857','8035','6920','6146','4062','285A','5801','5803']; rows=[]
for c in codes:
    G=B[B.code==c]; days=sorted(G.d.unique())
    for i in range(1,len(days)):
        a=G[G.d==days[i]]; pa=G[G.d==days[i-1]]
        s=a[a.t>='12:00'].reset_index(drop=True)
        if len(s)<20: continue
        rng=np.median((pa[pa.t>'12:30'].eval('h-l')).to_numpy())
        H,L,C=s.h.to_numpy(),s.l.to_numpy(),s.c.to_numpy()
        for e in tri2.scan(list(s.t),H,L,C,rng*1.0,{**tri2.P,'mult':1.0,'mins':6},False):
            j=e['j']; sd=e['向き']; px=C[j]; st=e['損切り']
            def go(nb):
                end=min(len(C)-1,j+nb) if nb else len(C)-1
                for q in range(j+1,end+1):
                    if (sd>0 and L[q]<=st) or (sd<0 and H[q]>=st): return sd*(st-px)/px*100
                return sd*(C[end]-px)/px*100
            rows.append(dict(code=c,d=days[i],t=e['入り'],side=sd,risk=abs(px-st)/px*100,r30=go(6),close=go(None)))
R=pd.DataFrame(rows); R.to_csv('/mnt/project-files/charts/三角-5分足版-1222/過去検証_後場の引き方_0914-1222.csv',index=False)
mid=sorted(R.d.unique())[len(R.d.unique())//2]
def line(n,s): return f"{n}: {len(s)}回 30分{s.r30.mean():+.2f}% (勝率{(s.r30>0).mean():.0%}, t{s.r30.mean()/s.r30.std()*np.sqrt(len(s)):.1f}) 引け{s.close.mean():+.2f}% 損切り幅{s.risk.median():.2f}%"
for n,s in [('後場の新しい引き方',R),('前半',R[R.d<mid]),('後半',R[R.d>=mid]),('買い',R[R.side>0]),('売り',R[R.side<0]),('13:00前の入り',R[R.t<'13:00']),('13:00〜14:30',R[(R.t>='13:00')&(R.t<'14:30')]),('14:30以降',R[R.t>='14:30'])]: print(line(n,s))
