import numpy as np, pandas as pd, tri2, big5
f5=pd.read_csv('/mnt/project-files/charts/5分足60日/5分足_0911-1211_半導体8と1306.csv',header=None,names=['code','d','t','o','h','l','c','v'],dtype={'code':str,'d':str})
f5=f5[f5.d<'20261110']
b1=[]
for (c,d),g in big5.df.groupby(['code','d']):
    a=big5.bars5(g); a['code']=c; a['d']=d; b1.append(a[['code','d','t','o','h','l','c','v']])
B=pd.concat([f5,pd.concat(b1)]).sort_values(['code','d','t']).reset_index(drop=True)
B.to_csv('/tmp/tri/b5_all.csv',index=False)
codes=['6857','8035','6920','6146','4062','285A','5801','5803']
rows=[]
for c in codes:
    G=B[B.code==c]; days=sorted(G.d.unique())
    for i in range(1,len(days)):
        a=G[G.d==days[i]].reset_index(drop=True); pv=G[G.d==days[i-1]]
        if len(a)<40: continue
        rng=np.median((pv.h-pv.l).to_numpy())
        H,L,C=a.h.to_numpy(),a.l.to_numpy(),a.c.to_numpy()
        for e in tri2.scan(list(a.t),H,L,C,rng*tri2.P['mult'],tri2.P,False):
            j=e['j']; s=e['向き']; px=C[j]; st=e['損切り']
            def go(nb):
                end=min(len(C)-1,j+nb) if nb else len(C)-1
                for q in range(j+1,end+1):
                    if (s>0 and L[q]<=st) or (s<0 and H[q]>=st): return s*(st-px)/px*100
                return s*(C[end]-px)/px*100
            rows.append(dict(code=c,d=days[i],t=e['入り'],side=s,risk=abs(px-st)/px*100,r30=go(6),r60=go(12),close=go(None)))
R=pd.DataFrame(rows); R.to_csv('/mnt/project-files/charts/三角-5分足版-1222/過去検証_0912-1222_5分足三角.csv',index=False)
mid=sorted(R.d.unique())[len(R.d.unique())//2]
def line(n,s): return f"{n}: {len(s)}回 30分{s.r30.mean():+.2f}% (勝率{(s.r30>0).mean():.0%}, t{s.r30.mean()/s.r30.std()*np.sqrt(len(s)):.1f}) 60分{s.r60.mean():+.2f}% 引け{s.close.mean():+.2f}% 損切り幅{s.risk.median():.2f}%"
print(R.d.min(),R.d.max(),R.d.nunique(),'日')
for n,s in [('全部',R),('前半',R[R.d<mid]),('後半',R[R.d>=mid]),('買い',R[R.side>0]),('売り',R[R.side<0]),('前場入り',R[R.t<'12:00']),('後場入り',R[R.t>='12:00'])]: print(line(n,s))
print(R.groupby('code').r30.agg(['count','mean']).round(2).T.to_string())
