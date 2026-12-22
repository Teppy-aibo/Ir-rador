import numpy as np, pandas as pd, tri2, itertools
B=pd.read_csv('/tmp/tri/b5_all.csv',dtype={'code':str,'d':str})
codes=['6857','8035','6920','6146','4062','285A','5801','5803']
def run(brk):
    rows=[]
    for c in codes:
        G=B[B.code==c]; days=sorted(G.d.unique())
        for i in range(1,len(days)):
            a=G[G.d==days[i]].reset_index(drop=True); pv=G[G.d==days[i-1]]
            if len(a)<40: continue
            rng=np.median((pv.h-pv.l).to_numpy()); H,L,C=a.h.to_numpy(),a.l.to_numpy(),a.c.to_numpy()
            for e in tri2.scan(list(a.t),H,L,C,rng*2.0,{**tri2.P,'brk':brk},False):
                j=e['j']; s=e['向き']; px=C[j]; st=e['損切り']
                def go(nb):
                    end=min(len(C)-1,j+nb) if nb else len(C)-1
                    for q in range(j+1,end+1):
                        if (s>0 and L[q]<=st) or (s<0 and H[q]>=st): return s*(st-px)/px*100
                    return s*(C[end]-px)/px*100
                risk=abs(px-st)/px*100
                rows.append(dict(code=c,d=days[i],t=e['入り'],side=s,risk=risk,r30=go(6),close=go(None),幅比=e['幅比'],steep=max(abs(e['su']),abs(e['sl'])),長さ=e['長さ']))
    return pd.DataFrame(rows)
def st(s):
    if len(s)<10: return f"{len(s)}回"
    return f"{len(s)}回 30分{s.r30.mean():+.2f}% t{s.r30.mean()/s.r30.std()*np.sqrt(len(s)):.1f} 1R当たり{(s.r30/s.risk).mean():+.2f}R 引け{s.close.mean():+.2f}%"
for brk in [0.1]:
    R=run(brk); am=R[R.t<'12:00']
    print(f"== 抜けの幅 {brk}: 全部 {st(R)} | 前場 {st(am)}")
    if brk==0.1: R0=R
R=R0; am=R[R.t<'12:00']
print('幅比 四分位',am.幅比.quantile([.25,.5,.75]).round(2).tolist(),' 急さ 四分位',am.steep.quantile([.25,.5,.75]).round(3).tolist())
for q in [0.2,0.3,0.4]: print(f"前場 頂点に近い(幅比<{q})除く: {st(am[am.幅比>=q])} / 近い方: {st(am[am.幅比<q])}")
for q in am.steep.quantile([.5,.75]).tolist(): print(f"前場 急な線(>{q:.3f})除く: {st(am[am.steep<=q])} / 急な方: {st(am[am.steep>q])}")
mid=sorted(am.d.unique())[len(am.d.unique())//2]
for name,f in [('頂点近く除く(0.2)',am.幅比>=0.2),('急な線除く',am.steep<=0.243),('両方',(am.幅比>=0.2)&(am.steep<=0.243))]:
    s=am[f]; print(name,st(s),'| 前半',st(s[s.d<mid]),'| 後半',st(s[s.d>=mid]))
