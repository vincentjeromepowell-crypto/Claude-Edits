import cv2, numpy as np, subprocess, json
U='/root/.claude/uploads/6269f648-2ec4-5ccd-b1fb-7a8f9b7bea54/'
def grab(f,t,gray=True):
    p=subprocess.run(['ffmpeg','-v','error','-ss',f'{t:.4f}','-i',f,'-frames:v','1','-f','rawvideo','-pix_fmt','gray','-'],capture_output=True).stdout
    pr=subprocess.run(['ffprobe','-v','error','-select_streams','v','-show_entries','stream=width,height:stream_side_data=rotation','-of','json',f],capture_output=True,text=True).stdout
    s=json.loads(pr)['streams'][0]; W,H=s['width'],s['height']
    if any(abs(d.get('rotation',0))==90 for d in s.get('side_data_list',[])): W,H=H,W
    return np.frombuffer(p,np.uint8).reshape(H,W)
out={}
for name,src,rt,st,box in [("app",U+'56c95e2a-ScreenRecording_12-13-2026_09-00-22_1.mp4',26.667,7.537,(40,1020,1050,1780)),
                           ("pip",U+'184d868f-not_influencers_take_1.mp4',39.333,1.713,(0,1000,1080,1650))]:
    R=grab('ref/reference.mov',rt); best=None
    for dt in np.arange(-0.1,0.11,1/60):
        S=grab(src,st+dt)
        for sc in np.linspace(0.78 if name=='app' else 0.55,0.84 if name=='app' else 0.575,25):
            T=cv2.resize(S,None,fx=sc,fy=sc,interpolation=cv2.INTER_AREA)
            x0,y0,x1,y1=box; F=R[y0:y1,x0:x1]
            # template: part of source visible in box -> use a central chunk of T that must lie inside
            if name=='app': Tc=T[T.shape[0]-700:T.shape[0]-40, 20:-20]; off=(20,T.shape[0]-700)
            else: Tc=T[20:-20,20:-20]; off=(20,20)
            if Tc.shape[0]>F.shape[0] or Tc.shape[1]>F.shape[1]: continue
            r=cv2.matchTemplate(F,Tc,cv2.TM_CCOEFF_NORMED); _,mx,_,loc=cv2.minMaxLoc(r)
            if best is None or mx>best[0]: best=(mx,sc,dt,loc[0]+x0-off[0],loc[1]+y0-off[1],T.shape)
    mx,sc,dt,x,y,sh=best
    out[name]=dict(score=round(float(mx),4),scale=round(float(sc),5),dt=round(float(dt),4),x=int(x),y=int(y),w=sh[1],h=sh[0])
    print(name,out[name])
json.dump(out,open('build/vidgeom.json','w'),indent=1)
