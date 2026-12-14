import numpy as np, subprocess, cv2, json
U='/root/.claude/uploads/6269f648-2ec4-5ccd-b1fb-7a8f9b7bea54/'
rec=U+'56c95e2a-ScreenRecording_12-13-2026_09-00-22_1.mp4'
def refreg():
    p=subprocess.run(['ffmpeg','-v','error','-ss',str(688/30),'-i','ref/reference.mov','-vf','fps=30,crop=1080:760:0:1010','-frames:v','268','-f','rawvideo','-pix_fmt','gray','-'],capture_output=True).stdout
    return np.frombuffer(p,np.uint8).reshape(-1,760,1080).astype(np.float32)
R=refreg(); idx=list(range(5,268,20))
def recframes(start,sc):
    w=int(round(1180*sc/2)*2); h=int(round(2556*sc/2)*2)
    p=subprocess.run(['ffmpeg','-v','error','-ss',f'{start:.4f}','-i',rec,'-vf',f'setpts=(PTS-STARTPTS)/2,fps=30,scale={w}:{h}:flags=area','-frames:v','268','-f','rawvideo','-pix_fmt','gray','-'],capture_output=True).stdout
    return np.frombuffer(p,np.uint8).reshape(-1,h,w).astype(np.float32),w,h
res=[]
for sc in [0.8100,0.8125,0.8150,0.8203]:
    for st in np.arange(0.00,0.21,0.0333):
        F,w,h=recframes(st,sc); best=None
        for x in range(54,64,2):
            for ybot in range(1752,1764,2):
                y=ybot-h; e=0
                for i in idx:
                    if i>=len(F): continue
                    top=1032; vis=F[i][top-y:ybot-y, :min(w,1080-x)]
                    tg=R[i][top-1010:ybot-1010, x:x+vis.shape[1]]
                    e+=np.abs(vis-tg).mean()
                e/=len(idx)
                if best is None or e<best[0]: best=(e,x,ybot)
        res.append((best[0],sc,round(st,3),best[1],best[2])); print(res[-1],flush=True)
print('BEST',min(res))
