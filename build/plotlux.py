"""Illuminance plot of a layout on the 5 ft grids: python build/plotlux.py <layout.json> <out.png>"""
import sys,json,numpy as np,matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
sys.path[:0]=['calcs','src']; import lighting as L, model as M
lay=json.load(open(sys.argv[1])); Zs=L.zones()
poles=[L.from_dict(p) for p in lay['poles']]
fig,ax=plt.subplots(figsize=(13,20),dpi=90)
parts,_=M.pavement()
for k,pp in parts.items():
    for g in getattr(pp,'geoms',[pp]): ax.plot(*g.exterior.xy,color='0.6',lw=.5)
for k,(t,poly) in Zs.items():
    X,Y=L.grid_points(poly,5.0); Z=L.zone_z(k,X,Y)
    E=sum((L.illum(p,X,Y,Z) for p in poles),np.zeros(len(X)))
    sc=ax.scatter(X,Y,c=E,s=2,cmap='viridis',vmin=0,vmax=25)
    i=np.argmin(E); ax.plot(X[i],Y[i],'rx',ms=10); ax.text(X[i],Y[i],f' {k} min {E[i]:.1f}',color='r',fontsize=8)
for p in poles:
    ax.plot(p.x,p.y,'o',color='orange',ms=4); ax.plot([p.x,p.lx],[p.y,p.ly],'-',color='orange',lw=1); ax.text(p.x,p.y,p.id,fontsize=6)
for g,v in M.gores().items(): ax.plot(*v['xy'],'r*',ms=10)
ax.set_aspect('equal'); plt.colorbar(sc,shrink=.4); plt.savefig(sys.argv[2],bbox_inches='tight')
