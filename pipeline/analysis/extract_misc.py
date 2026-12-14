import cv2, numpy as np, subprocess, json
U='/root/.claude/uploads/6269f648-2ec4-5ccd-b1fb-7a8f9b7bea54/'
J=np.load('an/J.npy')
def grab(f,t):
    p=subprocess.run(['ffmpeg','-v','error','-ss',f'{t:.4f}','-i',f,'-frames:v','1','-f','rawvideo','-pix_fmt','bgr24','-'],capture_output=True).stdout
    return np.frombuffer(p,np.uint8).reshape(1920,1080,3)
if 0:
  pass
# 1) scam card: exact rect via edges of diff vs main, median over frames
crops=[]
for f in range(230,258,3):
    R=grab('ref/reference.mov',f/30).astype(int); M=grab('main/main.mov',J[f]/30).astype(int)
    d=(np.abs(R-M).max(2)>30)
    sub=d[1000:1500,200:900]
    rows=np.where(sub.mean(1)>0.6)[0]; cols=np.where(sub.mean(0)>0.6)[0]
    crops.append((rows.min()+1000,rows.max()+1000,cols.min()+200,cols.max()+200))
y0,y1,x0,x1=[int(np.median([c[k] for c in crops])) for k in range(4)]
print('scam rect',x0,y0,x1-x0+1,y1-y0+1)
stack=np.stack([grab('ref/reference.mov',f/30)[y0:y1+1,x0:x1+1] for f in range(230,258,3)])
cv2.imwrite('build/scam.png',np.median(stack,0).astype(np.uint8))
# 2) red sticker: site frame f560, compare to main + site screenshot composite
fit=json.load(open('an/fit.json'))['site']
S=cv2.imread(fit['src']); S=cv2.resize(S,(fit['w'],fit['h']),interpolation=cv2.INTER_AREA)
f=560; R=grab('ref/reference.mov',f/30).astype(np.float32)
base=grab('main/main.mov',J[f]/30).copy(); base[fit['y']:fit['y']+fit['h'],fit['x']:fit['x']+fit['w']]=S
base=base.astype(np.float32)
red=np.array([30,20,225],np.float32)  # BGR guess, refine from saturated pixels
sat=(R[:,:,2]>180)&(R[:,:,1]<70)&(R[:,:,0]<70); red=np.median(R[sat],0); print('red BGR',red)
num=((R-base)*(red-base)).sum(2); den=((red-base)**2).sum(2)+1e-3
a=np.clip(num/den,0,1); a[np.abs(R-base).max(2)<25]=0
reg=np.zeros_like(a); reg[860:1420,300:1080]=1; a*=reg; a[(R[:,:,2]-R[:,:,1])<60]=0
ys,xs=np.where(a>0.3); print('sticker bbox',xs.min(),ys.min(),xs.max(),ys.max())
bx0,by0,bx1,by1=max(0,xs.min()-4),ys.min()-4,min(1080,xs.max()+5),ys.max()+5
rgba=np.dstack([np.full((by1-by0,bx1-bx0,3),red,np.float32),a[by0:by1,bx0:bx1]*255]).astype(np.uint8)
cv2.imwrite('build/circle.png',rgba); json.dump(dict(scam=[x0,y0,x1-x0+1,y1-y0+1],circle=[int(bx0),int(by0)]),open('build/misc.json','w'))
# when does the circle first appear?
for f in []:
    R=grab('ref/reference.mov',f/30).astype(int)[by0:by1,bx0:bx1]
    print(f, f/30, int(((R[:,:,2]>170)&(R[:,:,1]<80)).sum()), end=' | ')
