# 5分足の「大きい三角」: 起点=前の抜けの後の一番高い/安い足、2点目=線を壊さない一番新しい山/谷
import numpy as np, pandas as pd, det5
df=pd.read_csv('/tmp/tri/m1.csv',header=None,names=['code','d','t','o','h','l','c','v'],dtype={'code':str,'d':str})
def bars5(g):
    g=g.copy(); mm=g.t.str[:2].astype(int)*60+g.t.str[3:].astype(int)
    g['b']=((mm-1)//5)*5+5   # 9:01-9:05 -> 9:05 の足（アプリの表示に合わせて終わりの時刻）
    a=g.groupby('b').agg(o=('o','first'),h=('h','max'),l=('l','min'),c=('c','last'),v=('v','sum')).reset_index()
    a['t']=a.b.map(lambda x:f"{x//60:02d}:{x%60:02d}")
    return a
P=dict(mult=2.0,mins=8,touch=4,minspan=6,maxspan=70,conv=0.7,anch=0.6,tolm=0.5,brk=0.15,whole=True)
def run(code,d,**kw):
    p={**P,**kw}
    g=df[(df.code==code)&(df.d==d)]
    if len(g)<50: return []
    a=bars5(g)
    prev=df[(df.code==code)&(df.d<d)]
    pd_=sorted(prev.d.unique())
    if pd_:
        rng=np.median((bars5(prev[prev.d==pd_[-1]]).eval('h-l')).to_numpy())
    else: rng=np.median((a.h-a.l)[:12])
    det5.MINS=p['mins'];det5.TOUCH=p['touch'];det5.MULTV=p['mult'];det5.BRK=p['brk'];det5.ANCH=p['anch']
    det5.OSC=0;det5.NOREUSE=True;det5.SLOPE=99
    segs=[a] if p['whole'] else [a[a.t<'12:00'].reset_index(drop=True),a[a.t>'12:30'].reset_index(drop=True)]
    out=[]
    for s in segs:
        T,H,L,C=list(s.t),s.h.to_numpy(),s.l.to_numpy(),s.c.to_numpy()
        for e in det5.tri_scan(T,H,L,C,rng*p['mult'],0,minspan=p['minspan'],maxspan=p['maxspan'],tolm=p['tolm'],conv=p['conv'],look=20):
            e['code']=code;e['d']=d;e['rng']=rng;out.append(e)
    return out
if __name__=='__main__':
    import sys
    for e in run(sys.argv[1],sys.argv[2]): print(e['入り'],e['向き'],e['入り値'],e['上の辺'],e['下の辺'],round(e['rng']))
