import cv2, numpy as np, subprocess, json, itertools
fit=json.load(open('an/fit.json'))['wallet']
def grab(f,t):
    p=subprocess.run(['ffmpeg','-v','error','-ss',f'{t:.4f}','-i',f,'-frames:v','1','-f','rawvideo','-pix_fmt','bgr24','-'],capture_output=True).stdout
    return np.frombuffer(p,np.uint8).reshape(1920,1080,3)
R=grab('ref/reference.mov',13.0).astype(np.float32)
S=cv2.resize(cv2.imread(fit['src']),(fit['w'],fit['h']),interpolation=cv2.INTER_AREA).astype(np.float32)
x,y,w,h=fit['x'],fit['y'],fit['w'],fit['h']; Rw=R[y:y+h,x:x+w]
g=cv2.cvtColor(Rw.astype(np.uint8),cv2.COLOR_BGR2GRAY).astype(np.float32); gs=cv2.cvtColor(S.astype(np.uint8),cv2.COLOR_BGR2GRAY).astype(np.float32)
hf=np.abs(g-cv2.blur(g,(3,3))); hs=np.abs(gs-cv2.blur(gs,(3,3)))
# grain where screenshot is flat but ref has HF energy
m=((hf>3)&(hs<1)).astype(np.float32); m=cv2.blur(m,(41,41))>0.25
cols=np.where(m.mean(0)>0.5)[0]; rows=np.where(m[:,cols.min():cols.max()].mean(1)>0.5)[0]
bx0,bx1,by0,by1=int(cols.min()),int(cols.max()),int(rows.min()),int(rows.max())
print('grain rect wallet coords',bx0,by0,bx1-bx0+1,by1-by0+1,'frame',bx0+x,by0+y)
src=S[by0:by1+1,bx0:bx1+1]; tgt=Rw[by0:by1+1,bx0:bx1+1]
best=None
for k in [20,40,60,90,120,160]:
  for side in ['sym','left','right']:
    ker=np.zeros((1,k),np.float32)
    if side=='sym': ker[:]=1
    elif side=='left': ker[0,k//2:]=1   # pulls content from the right -> streaks extend to the left
    else: ker[0,:k//2+1]=1
    ker/=ker.sum(); B=cv2.filter2D(src,-1,ker,borderType=cv2.BORDER_REPLICATE)
    X=np.stack([src.reshape(-1),B.reshape(-1),np.ones(src.size,np.float32)],1)
    c,_,_,_=np.linalg.lstsq(X,tgt.reshape(-1),rcond=None)
    e=np.abs(X@c-tgt.reshape(-1)).mean()
    if best is None or e<best[0]: best=(e,k,side,c)
e,k,side,c=best; print('best err',e,'k',k,side,'coef sharp,smear,const',c)
ker=np.zeros((1,k),np.float32)
if side=='sym': ker[:]=1
elif side=='left': ker[0,k//2:]=1
else: ker[0,:k//2+1]=1
ker/=ker.sum(); B=cv2.filter2D(src,-1,ker,borderType=cv2.BORDER_REPLICATE)
o=c[0]*src+c[1]*B+c[2]; res=tgt-o; print('grain std',float(res.std()))
json.dump(dict(rect=[bx0,by0,bx1-bx0+1,by1-by0+1],k=k,side=side,coef=[float(v) for v in c],grain=float(res.std())),open('build/wallet_blur.json','w'))
rng=np.random.default_rng(1); on=o+rng.normal(0,res.std(),o.shape[:2])[...,None]
cv2.imwrite('an/wal_cmp.png',np.hstack([tgt,np.clip(on,0,255)]).astype(np.uint8)[::2,::2])
