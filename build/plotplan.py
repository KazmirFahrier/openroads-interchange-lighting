"""Site plan over a LiDAR hillshade: python build/plotplan.py [xmin xmax ymin ymax [poles.json [out.png]]]"""
import sys,json,numpy as np,matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
sys.path.insert(0,'src'); import model as M, dem
z,x0,y0,c=dem.load()
gy,gx=np.gradient(z,c); sl=np.arctan(np.hypot(gx,gy)); asp=np.arctan2(-gx,gy)
hs=np.sin(.8)*np.cos(sl)+np.cos(.8)*np.sin(sl)*np.cos(np.radians(315)-asp)
box=[float(a) for a in sys.argv[1:5]] if len(sys.argv)>4 else [1092900,1094900,980500,983800]
fig,ax=plt.subplots(figsize=(14,14*(box[3]-box[2])/(box[1]-box[0])),dpi=100)
ax.imshow(hs,origin='lower',extent=[x0,x0+z.shape[1]*c,y0,y0+z.shape[0]*c],cmap='gray',alpha=.6)
parts,_=M.pavement()
for k,p in parts.items():
    for g in getattr(p,'geoms',[p]): ax.fill(*g.exterior.xy,alpha=.35,color='tab:blue')
A=M.aligns()
for k,a in A.items():
    e=a.edge(0); ax.plot(e[:,0],e[:,1],'k-',lw=.6)
    for s in range(0,int(a.length),100):
        p=a.xy(s); ax.plot(*p,'k|',ms=3)
        if s%500==0: ax.text(*p,f'{k} {a.station_label(s)}',fontsize=6)
for g,v in M.gores().items(): ax.plot(*v['xy'],'r*',ms=10); ax.text(*v['xy'],' gore '+g,color='r',fontsize=8)
if len(sys.argv)>5:
    for p in json.load(open(sys.argv[5])):
        ax.plot(p['x'],p['y'],'o',color='orange',ms=6); ax.text(p['x'],p['y'],' '+p['id'],fontsize=7,color='darkorange')
ax.set_xlim(box[0],box[1]); ax.set_ylim(box[2],box[3]); ax.set_aspect('equal'); ax.grid(alpha=.3)
plt.savefig(sys.argv[6] if len(sys.argv)>6 else 'build/plan.png',bbox_inches='tight')
