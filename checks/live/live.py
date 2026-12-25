import sys, numpy as np, pandas as pd
import os; sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','tri5m'))
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from matplotlib import font_manager
font_manager.fontManager.addfont('/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf'); plt.rcParams['font.family']='IPAGothic'
import tri2
from det import pivots
S=[('7203','自動車','トヨタ'),('7267','自動車','ホンダ'),('7201','自動車','日産'),('9201','空運','JAL'),
('8306','銀行','三菱UFJ'),('8316','銀行','三井住友'),('8604','証券','野村'),('8058','商社','三菱商事'),
('8001','商社','伊藤忠'),('1605','資源','INPEX'),('5401','鉄鋼','日本製鉄'),('9101','海運','郵船'),
('6758','電機','ソニーG'),('6501','電機','日立'),('7011','防衛','三菱重工'),('7013','防衛','IHI'),
('8801','不動産','三井不'),('8802','不動産','三菱地所'),('9432','通信','NTT'),('9984','通信','SBG'),
('4502','医薬','武田'),('9983','小売','ファストリ'),('5803','電線','フジクラ'),('1306','指数','TOPIX連動'),
('6857','半導体','アドテスト'),('8035','半導体','東エレク'),('285A','半導体','キオクシア'),('4062','半導体','イビデン'),
('6330','レアアース','東洋エンジ'),('4082','レアアース','第一稀元素'),('2768','レアアース','双日'),('6269','レアアース','三井海洋'),
('5713','レアアース','住友鉱'),('5711','レアアース','三菱マテ')]
NAME={c:f"{n}［{k}］" for c,k,n in S}; ORDER=[c for c,_,_ in S]
df=pd.read_csv(sys.argv[1],header=None,names=['code','d','t','o','h','l','c','v'],dtype={'code':str,'d':str})
out=sys.argv[2]; today=df.d.max()
def bars5(g):
    g=g.copy(); mm=g.t.str[:2].astype(int)*60+g.t.str[3:].astype(int)
    g['b']=((mm-1)//5)*5+5
    a=g.groupby('b').agg(o=('o','first'),h=('h','max'),l=('l','min'),c=('c','last'),v=('v','sum')).reset_index()
    a['t']=a.b.map(lambda x:f"{x//60:02d}:{x%60:02d}")
    cnt=g.groupby('b').size().reindex(a.b).to_numpy()
    if len(a)>1 and cnt[-1]<5 and a.t.iloc[-1] not in ('11:30','15:30'): a=a.iloc[:-1]   # できかけの足は外す
    return a.reset_index(drop=True)
P=tri2.P
def edge(X,idx,k,sign,thr,C,H,L):
    for a in idx:
        for b in reversed(idx):
            if b-a<3 or b>k: continue
            s=(X[b]-X[a])/(b-a); f=lambda x:X[a]+s*(x-a)
            if sign*s>P['rev']*thr*0.1: continue
            xs=np.arange(a,k+1)
            if sign<0 and (np.any(C[xs]<f(xs)-P['tolc']*thr) or np.any(L[xs]<f(xs)-P['tolw']*thr)): continue
            if sign>0 and (np.any(C[xs]>f(xs)+P['tolc']*thr) or np.any(H[xs]>f(xs)+P['tolw']*thr)): continue
            return a,b,f
    return None
NR=-(-len(S)//4); fig,axs=plt.subplots(NR,4,figsize=(16,24*NR/7)); lines=[]
last_t=''
for ax,code in zip(axs.flat,ORDER):
    g=df[(df.code==code)&(df.d==today)]
    if g.empty: ax.axis('off'); continue
    a=bars5(g); last_t=max(last_t,g.t.max())
    prev=df[(df.code==code)&(df.d<today)]; pdays=sorted(prev.d.unique())
    rng=np.median(bars5(prev[prev.d==pdays[-1]]).eval('h-l')); thr=rng*P['mult']
    T,H,L,C=list(a.t),a.h.to_numpy(),a.l.to_numpy(),a.c.to_numpy(); n=len(C); k=n-1
    for i in range(n):
        col='#e05050' if C[i]>=a.o[i] else '#3070d0'
        ax.vlines(i,L[i],H[i],color=col,lw=0.8); ax.bar(i,abs(C[i]-a.o[i]) or rng*0.02,bottom=min(a.o[i],C[i]),color=col,width=0.7)
    ev=tri2.scan(T,H,L,C,thr,P,open_end=False) if n>=10 else []
    floor=0
    for e in ev:
        a0,h0,a1,h1,b0,l0,b1,l1=e['線']; j=e['j']
        for (i0,v0,i1,v1) in [(a0,h0,a1,h1),(b0,l0,b1,l1)]:
            s=(v1-v0)/(i1-i0); xs=np.array([i0,j]); ax.plot(xs,v0+s*(xs-i0),color='gray',lw=1.2)
        ax.annotate(('上抜け ' if e['向き']>0 else '下抜け ')+e['入り'],(j,e['入り値']),xytext=(0,12 if e['向き']>0 else -16),textcoords='offset points',ha='center',fontsize=8,color='green' if e['向き']>0 else 'purple',arrowprops=dict(arrowstyle='->',color='gray'))
        lines.append(f"{NAME[code]} {e['入り']} {'上抜け' if e['向き']>0 else '下抜け'} {e['入り値']:g}（済み）"); floor=j
    piv=pivots(H,L,thr)
    hs=sorted({q[1] for q in piv if q[0]=='H' and q[3]<=k and q[1]>=floor}|({floor+int(np.argmax(H[floor:k+1]))} if k>floor else set()))
    ls=sorted({q[1] for q in piv if q[0]=='L' and q[3]<=k and q[1]>=floor}|({floor+int(np.argmin(L[floor:k+1]))} if k>floor else set()))
    msg=[]
    u=edge(H,hs,k,1,thr,C,H,L) if k-floor>=4 else None
    l=edge(L,ls,k,-1,thr,C,H,L) if k-floor>=4 else None
    for res,nm,col in [(u,'上の辺','orange'),(l,'下の辺','deepskyblue')]:
        if res:
            a0,b0,f=res; xs=np.array([a0,k+3]); ax.plot(xs,f(xs),color=col,lw=1.8)
            msg.append(f"{nm} {T[a0]}→{T[b0]} いま{f(k):,.0f}")
    title=f"{NAME[code]} {C[-1]:,.0f}"
    if msg: lines.append(f"{NAME[code]}（{C[-1]:,.0f}）: "+" / ".join(msg)+("　★三角" if u and l else ""))
    ticks=[i for i,t in enumerate(T) if t.endswith(':00') or t.endswith(':30')]
    ax.set_xticks(ticks); ax.set_xticklabels([T[i] for i in ticks],fontsize=7); ax.tick_params(axis='y',labelsize=7)
    ax.set_xlim(-1,max(n+3,20)); ax.set_title(title+("　★三角" if u and l else ""),fontsize=10); ax.grid(alpha=0.2)
for ax in axs.flat[len(ORDER):]: ax.axis('off')
fig.suptitle(f"{today[4:6]}/{today[6:]} 5分足（約15分遅れ・最後の足 {last_t}）　橙=上の辺　水色=下の辺　灰=抜けた三角",fontsize=12)
fig.tight_layout(rect=(0,0,1,0.98)); fig.savefig(out,dpi=80); plt.close(fig)
print("LAST",last_t)
for s in lines: print(s)
