import pandas as pd, numpy as np, run2, tri2, importlib
from ev import tm
D='/mnt/project-files/charts/三角-5分足版-1222/○×の返事/'
OX=pd.read_csv(D+'○×_アド東エレク_1222.csv',dtype=str); MISS=pd.read_csv(D+'機械が見落とした三角_1222.csv',dtype=str)
def tris(code,d,fn):  # 線の起点・終点の時刻
    return [dict(u0=e['上の辺'][0],u1=e['上の辺'][2],l0=e['下の辺'][0],l1=e['下の辺'][2],e=e) for e in fn(code,d)]
def same(a,b,tol=15):
    return all(abs(tm(a[k])-tm(b[k]))<=tol for k in ['u0','l0']) and all(abs(tm(a[k])-tm(b[k]))<=tol*2 for k in ['u1','l1'])
def v1(code,d):
    p=tri2.P; import tri2_v1; return run2.run(code,d,open_end=True)
OLD={}
def score(fn,verbose=False):
    keep={'○':0,'△':0,'×':0}; tot={'○':0,'△':0,'×':0}; found=0; extra=0
    for (c,d),g in OX.groupby(['code','date']):
        old=OLD[(c,d)]; new=tris(c,d,fn)
        for _,r in g.iterrows():
            o=old[int(r.no)-1]; tot[r['mark']]+=1
            k=any(same(o,n) for n in new); keep[r['mark']]+=k
            if verbose and (k!=(r['mark']=='○')): print(c,d,r.no,r['mark'],'残る' if k else '消える')
    for _,r in MISS.iterrows():
        u=dict(u0=r['上の線の起点'],u1=r['上の線の終点'],l0=r['下の線の起点'],l1=r['下の線の終点'])
        new=tris(r.code,r.date,fn); f=any(same(u,n,20) for n in new); found+=f
        if verbose: print('見落とし',r.code,r.date,u,'○見つけた' if f else '×', [ (n['u0'],n['u1'],n['l0'],n['l1']) for n in new] if not f else '')
    # 余計: ○×をもらった日で、古い版にもラベルにもない新しい三角の数
    for (c,d),g in OX.groupby(['code','date']):
        for n in tris(c,d,fn):
            if not any(same(o,n) for o in OLD[(c,d)]): extra+=1
    return {'○残る':f"{keep['○']}/{tot['○']}",'△残る':f"{keep['△']}/{tot['△']}",'×残る':f"{keep['×']}/{tot['×']}",'見落とし発見':f"{found}/{len(MISS)}",'新しく増えた':extra}
for (c,d),_ in OX.groupby(['code','date']): OLD[(c,d)]=tris(c,d,lambda c,d:run2.run(c,d,open_end=True))
if __name__=='__main__':
    print('今の版',score(lambda c,d:run2.run(c,d,open_end=True)))
