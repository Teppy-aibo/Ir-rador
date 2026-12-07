import numpy as np, pandas as pd, run, det3, sys
df=run.df
codes=["6857","8035","6920","6146","4062","285A","5801","5803"]
def trades(mins=20,touch=4,conv=0.6,mult=1.0):
    det3.MINS=mins;det3.TOUCH=touch
    rows=[]
    for code in codes:
        dd=df[df.code==code]
        days=sorted(dd.d.unique())
        for d in days[1:]:
            day=dd[dd.d==d].reset_index(drop=True)
            for e in run.run(code,d,mult=mult):
                side=e['向き'];en=e['入り値'];stop=e['損切り'];risk=(en-stop)*side
                if risk<=0: continue
                jd=day.index[day.t==e['入り']][0]
                H=day.h.to_numpy();L=day.l.to_numpy();C=day.c.to_numpy()
                r={}
                for k in (1.0,1.5,2.0,99):
                    tgt=en+side*k*risk; ex=C[-1]
                    for x in range(jd+1,len(day)):
                        if (side>0 and L[x]<=stop) or (side<0 and H[x]>=stop): ex=stop;break
                        if (side>0 and H[x]>=tgt) or (side<0 and L[x]<=tgt): ex=tgt;break
                    r[f"利確{k}R" if k<99 else "引け"]=((ex-en)*side-0.001*en)/risk
                rows.append(dict(code=code,d=d,入り=e['入り'],向き=side,前場=e['入り']<"11:31",**r))
    return pd.DataFrame(rows)
def summ(R,label):
    dd=sorted(R.d.unique()); h=len(dd)//2
    cols=["利確1.0R","利確1.5R","利確2.0R","引け"]
    print(label,len(R),"回/銘柄日",round(len(R)/(8*len(dd)),2),{c:round(R[c].mean(),3) for c in cols},
          "前半/後半(1.5R)",round(R[R.d.isin(dd[:h])]["利確1.5R"].mean(),3),round(R[R.d.isin(dd[h:])]["利確1.5R"].mean(),3))
if __name__=="__main__":
    for mins,touch in [(20,4),(20,5),(25,5),(30,5),(20,6)]:
        R=trades(mins,touch); summ(R,f"mins{mins} touch{touch} 全部"); summ(R[R.前場],"  前場"); summ(R[~R.前場],"  後場")
