import numpy as np, pandas as pd, run5, det5
det5.MINS=20;det5.TOUCH=4;det5.NOREUSE=True;det5.CUT=("99","99");det5.SLOPE=0.16;import os;det5.OSC=int(os.environ.get("O","0"));det5.OSCT=1.0
df=run5.df; codes=["6857","8035","6920","6146","4062","285A","5801","5803"]
rows=[]
for code in codes:
    dd=df[df.code==code]; days=sorted(dd.d.unique())
    for d in days[1:]:
        day=dd[dd.d==d].reset_index(drop=True); H=day.h.to_numpy();L=day.l.to_numpy();C=day.c.to_numpy()
        for e in run5.run(code,d,mult=1.0):
            side=e['向き'];en=e['入り値'];stop=e['損切り'];risk=(en-stop)*side
            if risk<=0: continue
            jd=day.index[day.t==e['入り']][0]
            # 破った線の値（入りの時点の線を延長）
            s=e['s']; idx={t:i for i,t in enumerate(s.t)}
            ta,va,tb,vb=e['下の辺'] if side<0 else e['上の辺']; ia,ib=idx[ta],idx[tb]; sl=(vb-va)/(ib-ia); j0=idx[e['入り']]
            r={}
            for k in (1.0,1.5,2.0,99):
                for back in (False,True):
                    tgt=en+side*k*risk; ex=C[-1]
                    for x in range(jd+1,len(day)):
                        if (side>0 and L[x]<=stop) or (side<0 and H[x]>=stop): ex=stop;break
                        if (side>0 and H[x]>=tgt) or (side<0 and L[x]<=tgt): ex=tgt;break
                        if back:
                            lv=va+sl*(j0+(x-jd)-ia)
                            if (side>0 and C[x]<lv) or (side<0 and C[x]>lv): ex=C[x];break
                    r[("利確%gR"%k if k<99 else "引け")+("・戻ったら撤退" if back else "")]=((ex-en)*side-0.001*en)/risk
            rows.append(dict(code=code,d=d,入り=e['入り'],向き=side,前場=e['入り']<"11:31",損切り幅=risk/en*100,**r))
R=pd.DataFrame(rows); R.to_pickle('/tmp/tri/bt6.pkl')
dd=sorted(R.d.unique()); h=len(dd)//2
print(len(R),"回",round(len(R)/(8*len(dd)),2),"回/銘柄日 損切り幅中央値",round(R.損切り幅.median(),2),"%")
cols=[c for c in R.columns if c.startswith("利確") or c.startswith("引け")]
for name,g in [("全部",R),("前場",R[R.前場]),("後場",R[~R.前場])]:
    print("##",name,len(g))
    for c in cols:
        by=g.groupby('d')[c].mean(); t=by.mean()/(by.std()/np.sqrt(len(by)))
        print(f"  {c:16s} 平均{g[c].mean():+.3f}R 勝率{(g[c]>0).mean()*100:.0f}% 日ごとt{t:+.2f} 前半{g[g.d.isin(dd[:h])][c].mean():+.3f} 後半{g[g.d.isin(dd[h:])][c].mean():+.3f}")
