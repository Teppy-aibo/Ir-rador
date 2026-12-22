import sys, numpy as np
def load(p):
    T=[];O=[];H=[];L=[];C=[]
    for ln in open(p):
        t,o,h,l,c=ln.split(); T.append(t);O.append(float(o));H.append(float(h));L.append(float(l));C.append(float(c))
    return T,np.array(O),np.array(H),np.array(L),np.array(C)
def pivots(h,l,thr):
    piv=[];mode=0;hi=0;lo=0
    for j in range(1,len(h)):
        if mode==0:
            if h[j]>h[hi]:hi=j
            if l[j]<l[lo]:lo=j
            if lo<j and h[j]-l[lo]>=thr and lo<=hi: piv.append(("L",lo,l[lo],j));mode=1;hi=lo+int(np.argmax(h[lo:j+1]))
            elif hi<j and h[hi]-l[j]>=thr: piv.append(("H",hi,h[hi],j));mode=-1;lo=hi+int(np.argmin(l[hi:j+1]))
        elif mode==1:
            if h[j]>h[hi]:hi=j
            elif h[hi]-l[j]>=thr: piv.append(("H",hi,h[hi],j));mode=-1;lo=hi+int(np.argmin(l[hi:j+1]))
        else:
            if l[j]<l[lo]:lo=j
            elif h[j]-l[lo]>=thr: piv.append(("L",lo,l[lo],j));mode=1;hi=lo+int(np.argmax(h[lo:j+1]))
    return piv
def scan(T,O,H,L,C,thr,minspan=10,maxspan=60,tolm=0.5,start_idx=0):
    piv=pivots(H[start_idx:],L[start_idx:],thr); piv=[(a,b+start_idx,c,d+start_idx) for a,b,c,d in piv]
    ev=[];used=-1
    for k in range(start_idx,len(C)-1):
        if k<=used: continue
        conf=[p for p in piv if p[3]<=k]
        if len(conf)<4: continue
        l4=conf[-4:]
        if any(l4[i][0]==l4[i+1][0] for i in range(3)): continue
        hs=[p for p in l4 if p[0]=="H"]; ls=[p for p in l4 if p[0]=="L"]
        st=l4[0][1]
        if not(minspan<=k-st<=maxspan): continue
        su=(hs[1][2]-hs[0][2])/(hs[1][1]-hs[0][1]); sl=(ls[1][2]-ls[0][2])/(ls[1][1]-ls[0][1])
        up=lambda x:hs[0][2]+su*(x-hs[0][1]); lo=lambda x:ls[0][2]+sl*(x-ls[0][1])
        if su>0 or sl<0: continue
        if not(0<up(k)-lo(k)<0.7*(up(st)-lo(st))): continue
        tol=thr*tolm
        if any(C[x]>up(x)+tol or C[x]<lo(x)-tol for x in range(st,k+1)): continue
        for j in range(k+1,min(k+16,len(C))):
            if up(j)-lo(j)<=0: break
            if C[j]>up(j) or C[j]<lo(j):
                side=1 if C[j]>up(j) else -1
                stop=ls[-1][2] if side>0 else hs[-1][2]
                ev.append((T[st],T[k],T[j],side,C[j],stop,[(p[0],T[p[1]],p[2]) for p in l4]))
                used=j+5;break
        if used<k: used=k
    return ev
if __name__=="__main__":
    T,O,H,L,C=load(sys.argv[1])
    rng=np.median(H-L); print("1分の値幅の中央値",rng)
    st=T.index("12:30")
    for m in [1.5,2,2.5,3,4]:
        print("== MULT",m,"thr",rng*m)
        for e in scan(T,O,H,L,C,rng*m,start_idx=st): print(e)
