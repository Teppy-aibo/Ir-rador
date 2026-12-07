import numpy as np, pandas as pd, run4, det4
det4.MINS=20;det4.TOUCH=4;det4.NOREUSE=True;det4.CUT=("99","99");det4.SLOPE=0.16
df=run4.df; codes=["6857","8035","6920","6146","4062","285A","5801","5803"]
rows=[]
for code in codes:
    dd=df[df.code==code]; days=sorted(dd.d.unique())
    for d in days[1:]:
        day=dd[dd.d==d].reset_index(drop=True); H=day.h.to_numpy();L=day.l.to_numpy();C=day.c.to_numpy()
        for e in run4.run(code,d,mult=1.0):
            side=e['向き'];en=e['入り値'];stop0=e['損切り']
            s=e['s']; idx={t:i for i,t in enumerate(s.t)}; off=day.index[day.t==s.t.iloc[0]][0]
            def lf(edge):
                ta,va,tb,vb=edge; ia,ib=idx[ta],idx[tb]; sl=(vb-va)/(ib-ia); return lambda x:va+sl*(x-ia)
            up,lo=lf(e['上の辺']),lf(e['下の辺']); st=idx[e['形']]; w0=up(st)-lo(st)
            jd=off+idx[e['入り']]; risk=(en-stop0)*side
            if risk<=0 or w0<=0: continue
            brk=(lo if side<0 else up)
            r={}
            for name,tk,trail,back in [("損切り反対側・引け",None,False,False),("幅の半分で利確",0.5,False,False),("幅で利確",1.0,False,False),
                                      ("幅の半分で利確・戻ったら撤退",0.5,False,True),("幅の半分で半分利確→残りトレイル",0.5,True,False),("幅の半分で半分利確→残りトレイル・戻ったら撤退",0.5,True,True)]:
                stop=stop0; pnl=0; size=1.0; done=False; hit=False
                for x in range(jd+1,len(day)):
                    xi=x-off
                    if (side>0 and L[x]<=stop) or (side<0 and H[x]>=stop): pnl+=size*(stop-en)*side; size=0; break
                    if tk and not hit and ((side>0 and H[x]>=en+side*tk*w0) or (side<0 and L[x]<=en+side*tk*w0)):
                        tgt=en+side*tk*w0
                        if trail: pnl+=0.5*(tgt-en)*side; size=0.5; hit=True; stop=en
                        else: pnl+=(tgt-en)*side; size=0; break
                    if hit and trail:  # 直近5本の高安の外にトレイル
                        lo5=L[max(jd,x-4):x+1].min(); hi5=H[max(jd,x-4):x+1].max()
                        stop=max(stop,lo5) if side>0 else min(stop,hi5)
                    if back and not hit and xi<len(s):
                        if (side>0 and C[x]<brk(xi)) or (side<0 and C[x]>brk(xi)): pnl+=size*(C[x]-en)*side; size=0; break
                    if x>=off+len(s)-1 and False: pass
                pnl+=size*(C[-1]-en)*side
                r[name]=(pnl-0.001*en)/risk
            rows.append(dict(code=code,d=d,入り=e['入り'],前場=e['入り']<"11:31",幅R=w0/risk,**r))
R=pd.DataFrame(rows); dd=sorted(R.d.unique()); h=len(dd)//2
cols=[c for c in R.columns if c not in('code','d','入り','前場','幅R')]
print(len(R),"三角の幅は損切り幅の",round(R.幅R.median(),2),"倍（中央値）")
for name,g in [("全部",R),("前場",R[R.前場]),("後場",R[~R.前場])]:
    print("##",name,len(g))
    for c in cols:
        by=g.groupby('d')[c].mean(); t=by.mean()/(by.std()/np.sqrt(len(by)))
        print(f"  {c:24s} {g[c].mean():+.3f}R 勝率{(g[c]>0).mean()*100:.0f}% t{t:+.2f} 前半{g[g.d.isin(dd[:h])][c].mean():+.3f} 後半{g[g.d.isin(dd[h:])][c].mean():+.3f}")
