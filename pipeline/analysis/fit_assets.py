import cv2, numpy as np, subprocess, json
U='/root/.claude/uploads/6269f648-2ec4-5ccd-b1fb-7a8f9b7bea54/'
def grab(t):
    p=subprocess.run(['ffmpeg','-v','error','-ss',f'{t:.3f}','-i','ref/reference.mov','-frames:v','1','-f','rawvideo','-pix_fmt','bgr24','-'],capture_output=True).stdout
    return np.frombuffer(p,np.uint8).reshape(1920,1080,3)
jobs=[("tiktok",U+'200c8fbd-image.png',6.0,344),("dropship",U+'3d887e1e-image.jpg',7.0,568),
      ("site",U+'d365323a-image.jpg',17.5,968),("wallet",U+'ccb1768b-image.jpg',13.0,920),
      ("pay950",U+'593ed9b3-image.jpg',32.4,400),("pay1000",U+'1d849894-image.jpg',33.5,400),("earn",U+'504f85d2-image.jpg',35.2,792)]
res={}
for n,f,t,w in jobs:
    A=cv2.imread(f); F=grab(t); Fg=cv2.cvtColor(F,cv2.COLOR_BGR2GRAY); Ag=cv2.cvtColor(A,cv2.COLOR_BGR2GRAY)
    best=None
    for s in np.linspace(w/A.shape[1]*0.85,w/A.shape[1]*1.15,61):
        T=cv2.resize(Ag,None,fx=s,fy=s,interpolation=cv2.INTER_AREA)
        if T.shape[0]>1900 or T.shape[1]>1080: continue
        r=cv2.matchTemplate(Fg,T,cv2.TM_CCOEFF_NORMED); _,mx,_,loc=cv2.minMaxLoc(r)
        if best is None or mx>best[0]: best=(mx,s,loc,T.shape)
    mx,s,loc,sh=best
    res[n]=dict(scale=round(float(s),4),x=loc[0],y=loc[1],w=sh[1],h=sh[0],score=round(float(mx),3),src=f,t=t)
    print(n,res[n])
json.dump(res,open('an/fit.json','w'),indent=1)
