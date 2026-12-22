import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt, numpy as np, big5, run2
from matplotlib import font_manager
font_manager.fontManager.addfont('/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf'); plt.rcParams['font.family']='IPAGothic'
NAME={'7011':'三菱重工','8802':'三菱地所','6857':'アドテスト','8035':'東エレク','6920':'レーザー','6146':'ディスコ','4062':'イビデン','285A':'キオクシア','5801':'古河電工','5803':'フジクラ'}
def panel(ax,code,d):
    g=big5.df[(big5.df.code==code)&(big5.df.d==d)]; a=big5.bars5(g); x=np.arange(len(a))
    for i,r in a.iterrows():
        col='#e05050' if r.c>=r.o else '#3070d0'
        ax.vlines(i,r.l,r.h,color=col,lw=0.8); ax.bar(i,abs(r.c-r.o) or 0.5,bottom=min(r.o,r.c),color=col,width=0.7)
    ev=run2.run(code,d,open_end=True)
    for n,e in enumerate(ev):
        a0,h0,a1,h1,b0,l0,b1,l1=e['線']; end=e['j']
        for (i0,v0,i1,v1) in [(a0,h0,a1,h1),(b0,l0,b1,l1)]:
            s=(v1-v0)/(i1-i0); xs=np.array([i0,end]); ax.plot(xs,v0+s*(xs-i0),color='orange',lw=1.6)
        ax.text(a0,h0,f"[{n+1}]",fontsize=10,color='darkorange',fontweight='bold',va='bottom')
        if e['向き']:
            ax.annotate(f"[{n+1}]"+('買' if e['向き']>0 else '売')+f" {e['入り']}",(end,e['入り値']),xytext=(0,14 if e['向き']>0 else -18),textcoords='offset points',
                        ha='center',fontsize=8,color='green' if e['向き']>0 else 'purple',arrowprops=dict(arrowstyle='->',color='gray'))
    ticks=[i for i,t in enumerate(a.t) if t[3:]=='00' or t=='12:35']
    ax.set_xticks(ticks); ax.set_xticklabels([a.t[i] for i in ticks],fontsize=7); ax.tick_params(axis='y',labelsize=7)
    ax.set_title(f"{d[4:6]}/{d[6:]}  三角 {len(ev)}個"+("（引けで未抜け含む）" if any(not e['向き'] for e in ev) else ""),fontsize=10); ax.grid(alpha=0.2)
    return ev
if __name__=='__main__':
    import sys
    out='/mnt/project-files/charts/三角-5分足版-1222/○×用/'
    import os; os.makedirs(out,exist_ok=True)
    for code in sys.argv[1:]:
        days=sorted(big5.df[big5.df.code==code].d.unique())[1:]
        pages=[days[p:p+6] for p in range(0,len(days),6)]
        if len(pages)>1 and len(pages[-1])<=2: last=pages.pop(); pages[-1]=pages[-1]+last
        for i,ds in enumerate(pages):
            rows=(len(ds)+1)//2; fig,axs=plt.subplots(rows,2,figsize=(12,3.7*rows))
            for ax,d in zip(axs.flat,ds): panel(ax,code,d)
            for ax in list(axs.flat)[len(ds):]: ax.axis('off')
            fig.suptitle(f"{NAME[code]}（{code}） {i+1}/{len(pages)}枚目  データのある期間 {days[0][4:6]}/{days[0][6:]}〜{days[-1][4:6]}/{days[-1][6:]}  返事の例「{ds[0][4:6]}/{ds[0][6:]} [1]○ [2]×」",fontsize=11)
            fig.tight_layout(rect=(0,0,1,1-0.1/rows)); fig.savefig(out+f"{NAME[code]}_{i+1}_{ds[0][4:]}-{ds[-1][4:]}.png",dpi=90); plt.close(fig)
