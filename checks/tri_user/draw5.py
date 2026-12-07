import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt, numpy as np, pandas as pd, sys
import run5 as run, det5 as det3
from matplotlib import font_manager
font_manager.fontManager.addfont('/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf'); plt.rcParams['font.family']='IPAGothic'
det3.MINS=20;det3.TOUCH=4;det3.NOREUSE=True;det3.CUT=("99","99");import os;det3.ORDER="small";det3.SLOPE=0.16;det3.OSC=4;det3.OSCT=1.0
NAMES={"6857":"アドテスト","8035":"東エレク","6920":"レーザーテック","6146":"ディスコ","4062":"イビデン","285A":"キオクシア","5801":"古河電工","5803":"フジクラ"}
def result(day,e,k=1.5):
    side=e['向き'];en=e['入り値'];stop=e['損切り'];risk=(en-stop)*side
    jd=day.index[day.t==e['入り']][0];tgt=en+side*k*risk
    for x in range(jd+1,len(day)):
        if (side>0 and day.l[x]<=stop) or (side<0 and day.h[x]>=stop): return -1.0,day.t[x],"損切り"
        if (side>0 and day.h[x]>=tgt) or (side<0 and day.l[x]<=tgt): return k,day.t[x],"利確"
    return ((day.c.iloc[-1]-en)*side)/risk,"15:30","引け"
def draw(code,d,path):
    df=run.df; day=df[(df.code==code)&(df.d==d)].reset_index(drop=True)
    evs=run.run(code,d,mult=1.0)
    fig,axs=plt.subplots(2,1,figsize=(13,10))
    summ=[]
    for ax,(a,b,title) in zip(axs,(("09:00","11:31","前場"),("12:30","15:31","後場"))):
        s=day[(day.t>=a)&(day.t<b)].reset_index(drop=True); x=np.arange(len(s))
        for i,r in s.iterrows():
            col='#d62728' if r.c>=r.o else '#1f77b4'
            ax.vlines(i,r.l,r.h,color=col,lw=0.7); ax.vlines(i,min(r.o,r.c),max(r.o,r.c),color=col,lw=2.6)
        ax.plot(x,s.c.rolling(25).mean(),color='green',lw=0.8,label='25本線')
        tix=[i for i,t in enumerate(s.t) if t.endswith(':00') or t.endswith(':30')]
        ax.set_xticks(tix); ax.set_xticklabels([s.t[i] for i in tix])
        ax.grid(alpha=0.3); ax.set_title(f"{code} {NAMES.get(code,'')} {d[4:6]}/{d[6:]} {title}（1分足）")
        for e in evs:
            if not(a<=e['入り']<b): continue
            idx={t:i for i,t in enumerate(s.t)}
            j=idx[e['入り']]
            for (ta,va,tb,vb),c in ((e['上の辺'],'orange'),(e['下の辺'],'orange')):
                ia,ib=idx[ta],idx[tb]; sl=(vb-va)/(ib-ia); xs=np.array([ia,j+3]); ax.plot(xs,va+sl*(xs-ia),color=c,lw=1.6)
            k,tx,kind=result(day,e)
            mk='v' if e['向き']<0 else '^'
            ax.plot(j,e['入り値'],marker=mk,color='black',ms=10)
            ax.hlines(e['損切り'],j,min(j+25,len(s)-1),color='gray',ls='--',lw=1)
            ax.annotate(f"{e['入り']} {'売り' if e['向き']<0 else '買い'} {e['入り値']:g}\n→{kind} {k:+.1f}R",(j,e['入り値']),xytext=(5,-30 if e['向き']<0 else 20),textcoords='offset points',fontsize=9,
                        bbox=dict(boxstyle='round',fc='#ffe0e0' if k<0 else '#e0ffe0'))
            summ.append((e['入り'],e['向き'],e['入り値'],e['損切り'],kind,round(k,2)))
    plt.tight_layout(); plt.savefig(path,dpi=110); plt.close()
    return summ
if __name__=="__main__":
    d=sys.argv[1]
    for code in NAMES:
        r=draw(code,d,f"/mnt/project-files/charts/三角-機械-1207/v3/{d}_{code}_{NAMES[code]}.png"); print(code,NAMES[code],r)
