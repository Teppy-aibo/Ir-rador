import numpy as np, pandas as pd, det5
from det5 import tri_scan
det5.MINS=20;det5.TOUCH=4;det5.MULTV=1.5
df=pd.read_csv('/tmp/tri/m1.csv',header=None,names=['code','d','t','o','h','l','c','v'],dtype={'code':str,'d':str})
def sessions(g):
    for a,b in (("09:00","11:31"),("12:30","15:31")):
        s=g[(g.t>=a)&(g.t<b)].reset_index(drop=True)
        if len(s)>30: yield s
def run(code,d,mult=1.5,show=False):
    out=[]
    g=df[(df.code==code)]
    days=sorted(g.d.unique()); i=days.index(d)
    gg=g[g.d.isin(days[max(0,i-1):i+1])].reset_index(drop=True)
    for s in sessions(g[g.d==d]):
        before=gg[(gg.d<d)|((gg.d==d)&(gg.t<s.t.iloc[0]))].tail(60)
        rng=np.median((before.h-before.l).to_numpy()) if len(before)>=30 else np.median((s.h-s.l)[:30])
        T,H,L,C=list(s.t),s.h.to_numpy(),s.l.to_numpy(),s.c.to_numpy()
        for e in tri_scan(T,H,L,C,rng*mult,0,tolm=0.6):
            e['code']=code;e['d']=d;e['rng']=rng;e['s']=s;out.append(e)
    return out
if __name__=="__main__":
    for e in run('4062','20261207'):
        print({k:e[k] for k in ["接点","形","確定","入り","向き","入り値","損切り"]},e["上の辺"],e["下の辺"],e['rng'])
