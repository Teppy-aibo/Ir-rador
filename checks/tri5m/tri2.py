# 5分足の三角（てっちゃんの引き方に寄せる版）
# 線 = 2つの山（谷）を結ぶ線。起点はなるべく早く（大きい三角）、2点目はなるべく新しく。
# 線の内側に終値が収まる（ヒゲは少しはみ出してよい）。下の線が少し下向き（ウェッジ）も許す。
import numpy as np
from det import pivots
P=dict(fail=0,wedge=0,mult=2.0,mins=8,conv=0.7,anch=0.6,tolc=0.3,tolw=0.6,rev=0.15,brk=0.1,look=30,maxspan=80)
def line(i,vi,j,vj): s=(vj-vi)/(j-i); return (lambda x:vi+s*(x-i)),s
def scan(T,H,L,C,thr,p=P,open_end=False):
    piv=pivots(H,L,thr); ev=[]; floor=0; k=0; n=len(C); skip=set()
    while k<n-1:
        conf=[q for q in piv if q[3]<=k and q[1]>=floor]
        hs=sorted({q[1] for q in conf if q[0]=='H'}|{floor+int(np.argmax(H[floor:k+1]))})
        ls=sorted({q[1] for q in conf if q[0]=='L'}|{floor+int(np.argmin(L[floor:k+1]))})
        def best(idx,X,sign):
            for a in idx:                       # 早い起点から
                if k-a>p['maxspan']: continue
                for b in reversed(idx):         # 新しい2点目から
                    if b-a<3 or b>k: continue
                    f,s=line(a,X[a],b,X[b])
                    if sign*s> p['rev']*thr*0.1 and not p['wedge']: continue   # 上の線は上向き禁止・下の線は下向き少しまで
                    if p['wedge'] and sign*s> p['wedge']*thr: continue
                    xs=np.arange(a,k+1)
                    if sign<0:  # 下の線
                        if np.any(C[xs]<f(xs)-p['tolc']*thr) or np.any(L[xs]<f(xs)-p['tolw']*thr): continue
                    else:
                        if np.any(C[xs]>f(xs)+p['tolc']*thr) or np.any(H[xs]>f(xs)+p['tolw']*thr): continue
                    return a,b,f,s
            return None
        u=best(hs,H,1); l=best(ls,L,-1)
        ok=False
        if u and l and (u[0],u[1],l[0],l[1]) in skip: u=None
        if u and l:
            st=min(u[0],l[0]); up,lo=u[2],l[2]
            if k-st>=p['mins'] and max(u[0],l[0])-st<=p['anch']*(k-st) and u[1]>max(u[0],l[0]) and l[1]>max(u[0],l[0]):
                w0=up(st)-lo(st); wk=up(k)-lo(k)
                if w0>0 and 0<wk<p['conv']*w0: ok=True
        if ok:
            mb=thr*p['brk']; j=k+1
            side=0
            if C[j]>up(j)+mb: side=1
            elif C[j]<lo(j)-mb: side=-1
            if side:
                ev.append(dict(入り=T[j],向き=side,入り値=C[j],損切り=(L[l[1]] if side>0 else H[u[1]]),
                    上の辺=(T[u[0]],H[u[0]],T[u[1]],H[u[1]]),下の辺=(T[l[0]],L[l[0]],T[l[1]],L[l[1]]),
                    線=(u[0],H[u[0]],u[1],H[u[1]],l[0],L[l[0]],l[1],L[l[1]]),j=j,幅比=(up(j)-lo(j))/w0,su=u[3]/thr,sl=l[3]/thr,thr=thr,長さ=j-st))
                back=False
                if p['fail']:
                    for q in range(j+1,min(j+1+p['fail'],n)):
                        if (side>0 and C[q]<up(q)) or (side<0 and C[q]>lo(q)): back=True; break
                if back:
                    ev[-1]['ダマシ']=True; skip.add((u[0],u[1],l[0],l[1])); k=j+1; continue
                floor=j; k=j+1; continue
            if open_end and j==n-1:
                ev.append(dict(入り=None,向き=0,入り値=None,損切り=None,上の辺=(T[u[0]],H[u[0]],T[u[1]],H[u[1]]),
                    下の辺=(T[l[0]],L[l[0]],T[l[1]],L[l[1]]),線=(u[0],H[u[0]],u[1],H[u[1]],l[0],L[l[0]],l[1],L[l[1]]),j=j))
        k+=1
    return ev
