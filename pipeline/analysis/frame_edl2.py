import numpy as np, json, cv2
R=np.fromfile('an/ref.gray',np.uint8).reshape(-1,240,135); M=np.fromfile('an/main.gray',np.uint8).reshape(-1,240,135)
def small(X): return np.stack([cv2.resize(x[:110],(34,28),interpolation=cv2.INTER_AREA) for x in X]).reshape(len(X),-1).astype(np.float32)
r=small(R); m=small(M)
# global coarse: L1 via chunks
J=np.zeros(len(r),int); D=np.zeros(len(r))
for i in range(0,len(r),64):
    d=np.abs(r[i:i+64,None,:]-m[None,:,:]).mean(2)
    J[i:i+64]=d.argmin(1); D[i:i+64]=d.min(1)
# temporal consistency: prefer offset of neighbours (median filter on offsets)
off=J-np.arange(len(J))
from scipy.ndimage import median_filter
offm=median_filter(off,size=9,mode='nearest')
Rt=R[:,:110].astype(np.int16); Mt=M[:,:110].astype(np.int16)
J2=[];E2=[]
for i in range(len(R)):
    best=None
    for o in {off[i],offm[i]}:
        for j in range(i+o-3,i+o+4):
            if 0<=j<len(M):
                e=np.abs(Rt[i]-Mt[j]).mean()
                if best is None or e<best[0]: best=(e,j)
    E2.append(best[0]); J2.append(best[1])
J2=np.array(J2); E2=np.array(E2); off=J2-np.arange(len(J2))
runs=[]
for i,o in enumerate(off):
    if runs and abs(o-runs[-1]['o'])<=1: runs[-1]['e']=i; runs[-1]['os'].append(o); runs[-1]['o']=o
    else: runs.append(dict(s=i,e=i,o=o,os=[o]))
out=[]
for r_ in runs:
    o=int(np.median(r_['os'])); n=r_['e']-r_['s']+1; err=float(E2[r_['s']:r_['e']+1].mean())
    out.append(dict(ref_in=r_['s'],ref_out=r_['e'],main_in=r_['s']+o,main_out=r_['e']+o,off=o,n=n,err=round(err,2)))
    print(f"ref {r_['s']/30:6.2f}-{(r_['e']+1)/30:6.2f} ({n:3d}f) main {(r_['s']+o)/30:7.2f}-{(r_['e']+o+1)/30:7.2f} off {o:5d} err {err:.2f}")
json.dump(out,open('an/edl_frames.json','w')); np.save('an/J.npy',J2); np.save('an/err.npy',E2)
