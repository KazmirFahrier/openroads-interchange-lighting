"""Plan plot of the lighting network: python build/plotnet.py <layout.json> <network.json> <out.png>"""
import sys, json, numpy as np, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt
sys.path.insert(0, 'src'); import model as M, dem
lay, net = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
z, x0, y0, c = dem.load()
gy, gx = np.gradient(z, c); sl = np.arctan(np.hypot(gx, gy)); asp = np.arctan2(-gx, gy)
hs = np.sin(.8) * np.cos(sl) + np.cos(.8) * np.sin(sl) * np.cos(np.radians(315) - asp)
box = [1092700, 1095600, 980500, 984300]
fig, ax = plt.subplots(figsize=(14, 14 * (box[3] - box[2]) / (box[1] - box[0])), dpi=110)
ax.imshow(hs, origin='lower', extent=[x0, x0 + z.shape[1] * c, y0, y0 + z.shape[0] * c], cmap='gray', alpha=.5)
parts, _ = M.pavement()
for k, p in parts.items():
    for g in getattr(p, 'geoms', [p]): ax.fill(*g.exterior.xy, alpha=.3, color='tab:blue')
cols = plt.cm.tab10.colors
cid = {c['id']: i for i, c in enumerate(net['circuits'] + [net['camera_circuit']])}
for r in net['runs']:
    xy = np.array(r['xy'])
    col = cols[cid[r['circuits'][0]] % 10] if r['circuits'] else 'k'
    ax.plot(xy[:, 0], xy[:, 1], '-', color=col, lw=1.5 + 0.8 * (len(r['circuits']) - 1))
    if r['bore_ft'] > 0:
        ax.plot(xy[:, 0], xy[:, 1], ':', color='k', lw=1)
f = np.array(net['fiber']['xy']); ax.plot(f[:, 0], f[:, 1], '--', color='m', lw=1.5)
for n in net['nodes']:
    if n['kind'] == 'service':
        ax.plot(n['x'], n['y'], 's', color='r', ms=9); ax.text(n['x'], n['y'], ' ' + n['id'], color='r', fontsize=8)
    elif n['kind'] == 'pullbox':
        ax.plot(n['x'], n['y'], 's', mfc='none', mec='k', ms=3)
for p in lay['poles']:
    ax.plot(p['x'], p['y'], 'o', color='orange', ms=5); ax.text(p['x'], p['y'], ' ' + p['id'], fontsize=6)
ax.set_xlim(box[0], box[1]); ax.set_ylim(box[2], box[3]); ax.set_aspect('equal'); ax.grid(alpha=.3)
plt.savefig(sys.argv[3], bbox_inches='tight')
