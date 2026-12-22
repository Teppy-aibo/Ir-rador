import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt, numpy as np, big5, run2
from matplotlib import font_manager
font_manager.fontManager.addfont('/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf'); plt.rcParams['font.family']='IPAGothic'
NAME={'6857':'アドテスト','8035':'東エレク','6920':'レーザー','6146':'ディスコ','4062':'イビデン','285A':'キオクシア','5801':'古河電工','5803':'フジクラ'}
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
        if e['向き']:
            ax.annotate(('買' if e['向き']>0 else '売')+f"{n+1} {e['入り']}",(end,e['入り値']),xytext=(0,14 if e['向き']>0 else -18),textcoords='offset points',
                        ha='center',fontsize=8,color='green' if e['向き']>0 else 'purple',arrowprops=dict(arrowstyle='->',color='gray'))
    ticks=[i for i,t in enumerate(a.t) if t[3:]=='00' or t=='12:35']
    ax.set_xticks(ticks); ax.set_xticklabels([a.t[i] for i in ticks],fontsize=7); ax.tick_params(axis='y',labelsize=7)
    ax.set_title(f"{NAME[code]} {d[4:6]}/{d[6:]}  機械の三角 {len(ev)}個",fontsize=9); ax.grid(alpha=0.2)
    return ev
if __name__=='__main__':
    out='/mnt/project-files/charts/三角-5分足版-1222/'
    fig,axs=plt.subplots(1,2,figsize=(12,4.8))
    panel(axs[0],'6857','20261222'); panel(axs[1],'8035','20261222')
    fig.suptitle('12/22 機械の5分足の三角（オレンジ）。15:10までのデータ',fontsize=10); fig.tight_layout(); fig.savefig(out+'0_今日の比べ_1222.png',dpi=110); plt.close(fig)
    days=sorted(big5.df.d.unique()); days=[d for d in days if d>='20261111' and d!='20261222']
    for code in ['6857','8035']:
        for p in range(0,len(days),6):
            ds=days[p:p+6]; fig,axs=plt.subplots(3,2,figsize=(12,11))
            for ax,d in zip(axs.flat,ds): panel(ax,code,d)
            for ax in list(axs.flat)[len(ds):]: ax.axis('off')
            fig.tight_layout(); fig.savefig(out+f"{NAME[code]}_{p//6+1}_{ds[0][4:]}-{ds[-1][4:]}.png",dpi=90); plt.close(fig)
