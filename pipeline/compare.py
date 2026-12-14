import numpy as np, subprocess, sys, json
A,B=sys.argv[1],sys.argv[2]
def load(f):
    p=subprocess.run(['ffmpeg','-v','error','-i',f,'-vf','fps=30,scale=270:480','-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True).stdout
    return np.frombuffer(p,np.uint8).reshape(-1,480,270,3).astype(np.int16)
a=load(A); b=load(B); n=min(len(a),len(b)); print('frames',len(a),len(b))
d=np.array([np.abs(a[i]-b[i]).mean() for i in range(n)])
# shifted check (+-1 frame)
dm=np.array([np.abs(a[i]-b[i-1]).mean() if i>0 else 99 for i in range(n)]); dp=np.array([np.abs(a[i]-b[i+1]).mean() if i+1<n else 99 for i in range(n)])
print('median diff',np.median(d),'p90',np.percentile(d,90))
bad=np.where(d>4)[0]
runs=[]
for i in bad:
    if runs and i-runs[-1][1]<=2: runs[-1][1]=i
    else: runs.append([i,i])
for r0,r1 in runs:
    seg=slice(r0,r1+1)
    print(f"{r0/30:6.2f}-{(r1+1)/30:6.2f} ({r1-r0+1:3d}f) diff {d[seg].mean():5.1f}  prevframe {dm[seg].mean():5.1f} nextframe {dp[seg].mean():5.1f}")
np.save('an/cmp_d.npy',d)
