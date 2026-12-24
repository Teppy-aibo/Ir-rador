import pandas as pd, numpy as np
N={'7203':'トヨタ','7267':'ホンダ','7201':'日産','8306':'三菱UFJ','8316':'三井住友','8604':'野村','8058':'三菱商事','8001':'伊藤忠','6758':'ソニー','6501':'日立','8801':'三井不','8802':'三菱地所','7011':'三菱重工','7013':'IHI','6857':'アドテスト','8035':'東エレク','285A':'キオクシア','4062':'イビデン','5803':'フジクラ','9984':'SBG','9432':'NTT','9101':'郵船','4502':'武田','9983':'ファストリ','5401':'日本製鉄','1605':'INPEX','9201':'JAL','1306':'TOPIX'}
d=pd.read_csv('d1m.csv',header=None,names='c d t o h l cl v'.split(),dtype={'c':str})
d=d[(d.d==d.d.max())&(d.t<='13:29')]
d['b']=d.t.str[:3]+(d.t.str[3:].astype(int)//5*5).astype(str).str.zfill(2)
for c,g in d.groupby('c'):
  b=g.groupby('b').agg(h=('h','max'),l=('l','min'),c=('cl','last'),v=('v','sum')).reset_index()
  w=b[b.b>='12:30'].reset_index(drop=True)
  if len(w)<8: continue
  x=np.arange(len(w)); sh=np.polyfit(x,w.h,1)[0]; sl=np.polyfit(x,w.l,1)[0]
  hi=np.polyval(np.polyfit(x,w.h,1),len(w)-1); lo=np.polyval(np.polyfit(x,w.l,1),len(w)-1)
  hi0=np.polyval(np.polyfit(x,w.h,1),0); lo0=np.polyval(np.polyfit(x,w.l,1),0)
  last=w.c.iloc[-1]; ratio=(hi-lo)/(hi0-lo0)
  print(f"{N.get(c,c)}\t上傾き{sh/last*1e4:+.1f}\t下傾き{sl/last*1e4:+.1f}\t幅比{ratio:.2f}\t上{hi:,.1f}\t下{lo:,.1f}\t今{last:,.1f}\t幅{(hi-lo)/last*100:.2f}%")
