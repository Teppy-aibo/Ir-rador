import numpy as np
MINS=20;TOUCH=5;ORDER='small';OSC=0;OSCT=1.0;SLOPE=99;NOREUSE=False;CUT=('99','99');MULTV=1.5;BRK=0.15;ANCH=0.5
from det import load, pivots
def tri_scan(T,H,L,C,thr,s0=0,minspan=10,maxspan=60,tolm=0.5,conv=0.6,look=15):
    piv=pivots(H[s0:],L[s0:],thr); piv=[(a,b+s0,c,d+s0) for a,b,c,d in piv]
    tol=thr*tolm; ev=[]; used=-1; ustart=set(); floor=-1; mb=thr/MULTV*BRK
    for k in range(s0+minspan,len(C)-1):
        if k<=used: continue
        conf=[p for p in piv if p[3]<=k]
        starts=sorted({p[1] for p in conf if minspan<=k-p[1]<=maxspan and p[1]>floor},reverse=(ORDER=='small'))
        found=None
        for s in starts:
            A=s+int(np.argmax(H[s:k+1])); Lo=s+int(np.argmin(L[s:k+1]))
            def best(anchor,kind,sign):
                cands=[p for p in conf if p[0]==kind and anchor+3<=p[1]<=k]
                for p in sorted(cands,key=lambda p:-p[1]):
                    a_v=H[anchor] if kind=="H" else L[anchor]
                    sl=(p[2]-a_v)/(p[1]-anchor)
                    if sign*sl<0: continue   # 上の辺は下向きか横、下の辺は上向きか横
                    if abs(sl)>SLOPE*thr: continue
                    f=lambda x,a_v=a_v,sl=sl:a_v+sl*(x-anchor)
                    if kind=="H":
                        if any(q[2]>f(q[1])+tol for q in conf if q[0]=="H" and anchor<q[1]<=k): continue
                        if any(C[x]>f(x)+tol for x in range(anchor,k+1)): continue
                    else:
                        if any(q[2]<f(q[1])-tol for q in conf if q[0]=="L" and anchor<q[1]<=k): continue
                        if any(C[x]<f(x)-tol for x in range(anchor,k+1)): continue
                    tc=sum(1 for q in conf if q[0]==kind and anchor<=q[1]<=k and abs(q[2]-f(q[1]))<=tol)
                    return f,p,tc
                return None
            u=best(A,"H",-1); l=best(Lo,"L",1)
            if not u or not l: continue
            up,pu,tu=u; lo,pl,tl=l; st=min(A,Lo)
            if k-st<MINS or tu<2 or tl<2 or tu+tl<TOUCH: continue
            if max(A,Lo)-st>ANCH*(k-st): continue
            if st in ustart: continue
            if min(A,Lo)<=floor: continue
            w0=up(st)-lo(st); wk=up(k)-lo(k)
            if not(0<wk<conv*w0): continue
            if OSC:
                ps=[q for q in conf if st<=q[1]<=k]
                seq=[];okc=0
                for q in ps:
                    near=abs(q[2]-(up(q[1]) if q[0]=="H" else lo(q[1])))<=tol*OSCT
                    if near and (not seq or seq[-1]!=q[0]): seq.append(q[0])
                if len(seq)<OSC: continue
            found=(st,A,Lo,up,lo,pu,pl,tu,tl); break
        if not found: continue
        st,A,Lo,up,lo,pu,pl,tu,tl=found
        for j in range(k+1,min(k+look+1,len(C))):
            if up(j)-lo(j)<=0: break
            if C[j]>up(j)+mb or C[j]<lo(j)-mb:
                side=1 if C[j]>up(j) else -1
                ustart.add(st)
                if NOREUSE: floor=j
                if T[j]>=CUT[0] and T[j]<'12:00' or T[j]>=CUT[1]: break
                stop=pl[2] if side>0 else pu[2]
                ev.append(dict(接点=(tu,tl),形=T[st],確定=T[k],入り=T[j],向き=side,入り値=C[j],損切り=stop,
                    上の辺=(T[A],H[A],T[pu[1]],pu[2]),下の辺=(T[Lo],L[Lo],T[pl[1]],pl[2])))
                used=j+5; break
        else:
            continue
    return ev
if __name__=="__main__":
    import sys, det3
    T,O,H,L,C=load(sys.argv[1]); s0=T.index("12:30")
    for m in [1.0,1.5,2.0]:
        for mins in [15,20]:
            det3.MINS=mins;det3.TOUCH=4;det3.MULTV=m
            print("== MULT",m,"mins",mins)
            for e in det3.tri_scan(T,H,L,C,18*m,s0,tolm=0.6): print({k:e[k] for k in ["接点","形","確定","入り","向き","入り値","損切り"]},e["上の辺"],e["下の辺"])
