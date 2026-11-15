import geopandas as gpd, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from matplotlib.colors import LinearSegmentedColormap, LightSource
import time
t0=time.time()
hx = gpd.read_file("output/carte_wargame.gpkg", layer="hex")
z = hx["z_mean"].fillna(0).values
EXAG=4.0
cmap = LinearSegmentedColormap.from_list("alt",["#4f9a6b","#d8cf9a","#c8955a","#8a5a36","#f2efe9"])
zn=(z-z.min())/(z.max()-z.min())
ls=LightSource(azdeg=315, altdeg=45)
tops=[];sides=[];ct=[];cs=[]
for geom,zz,t in zip(hx.geometry,z,zn):
    xy=np.array(geom.exterior.coords)[:-1]
    h=zz*EXAG
    tops.append([(x,y,h) for x,y in xy]); ct.append(cmap(t))
    for i in range(len(xy)):
        (x0,y0),(x1,y1)=xy[i],xy[(i+1)%len(xy)]
        sides.append([(x0,y0,0),(x1,y1,0),(x1,y1,h),(x0,y0,h)])
        c=np.array(cmap(t)); c[:3]*=0.62; cs.append(c)
fig=plt.figure(figsize=(16,9),dpi=80); ax=fig.add_subplot(111,projection="3d")
ax.add_collection3d(Poly3DCollection(sides,facecolors=cs,edgecolors="none"))
ax.add_collection3d(Poly3DCollection(tops,facecolors=ct,edgecolors="#1f2f5a",linewidths=0.25))
b=hx.total_bounds
ax.set_xlim(b[0],b[2]); ax.set_ylim(b[1],b[3]); ax.set_zlim(0,z.max()*EXAG*3)
ax.set_box_aspect((b[2]-b[0],b[3]-b[1],(b[2]-b[0])*0.18))
ax.view_init(elev=38, azim=-62); ax.set_axis_off()
fig.subplots_adjust(0,0,1,1)
fig.savefig("../presentation/build/test_frame3d.png", facecolor="white")
print("OK", len(hx), "hexagones, rendu en %.1fs"%(time.time()-t0))
