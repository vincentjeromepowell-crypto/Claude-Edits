import json, numpy as np, subprocess, cv2
from PIL import Image, ImageDraw, ImageFont
U='/root/.claude/uploads/6269f648-2ec4-5ccd-b1fb-7a8f9b7bea54/'
S='/tmp/claude-0/s/984930115078/scratchpad/'
E=[s for s in json.load(open(S+'an/edl_frames.json')) if s['n']>=20]
segs=[]
for i,s in enumerate(E):
    a=s['ref_in']; b=E[i+1]['ref_in']-1 if i+1<len(E) else 1357
    if abs(s['ref_in']/30-13.30)<0.02: a=380  # wallet window belongs to "So like" take
    if i+1<len(E) and abs(E[i+1]['ref_in']/30-13.30)<0.02: b=379
    lag=round(s.get('alag_ms',0)/1000*60)/60   # snap to 60fps source frame
    segs.append(dict(ref_in=a,ref_out=b,start=(a+s['off'])/30+lag,dur=(b-a+1)/30))
assert segs[0]['ref_in']==0
cues=json.load(open(S+'an/cues_final.json'))
cl=[]
for i,c in enumerate(cues):
    nxt=cues[i+1]['a']-1 if i+1<len(cues) else 1357
    cl.append(dict(text=c['text'],**{'in':c['a'],'out':nxt}))
# emoji fit
def grab(f,t):
    p=subprocess.run(['ffmpeg','-v','error','-ss',f'{t:.4f}','-i',f,'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True).stdout
    return np.frombuffer(p,np.uint8).reshape(1920,1080,3)
R=grab(S+'ref/reference.mov',0.3).astype(np.float32)
f=ImageFont.truetype('/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf',109)
im=Image.new('RGBA',(160,160));ImageDraw.Draw(im).text((10,10),'💰',font=f,embedded_color=True)
g=np.asarray(im); ys,xs=np.where(g[:,:,3]>0); g=g[ys.min():ys.max()+1,xs.min():xs.max()+1].astype(np.float32)
best=None
for h in range(50,66,1):
    w=round(h*g.shape[1]/g.shape[0]); gg=cv2.resize(g,(w,h),interpolation=cv2.INTER_AREA); a=gg[:,:,3:]/255
    for x in range(700,730,1):
        for y in range(286,302,1):
            patch=R[y:y+h,x:x+w]; o=patch*(1-a)+gg[:,:,:3]*a
            e=(np.abs(o-patch)*0+np.abs(o-R[y:y+h,x:x+w])).mean() if False else np.abs((gg[:,:,:3]-patch)*a).sum()/a.sum()
            if best is None or e<best[0]: best=(e,x,y,w,h)
print('emoji',best)
fit=json.load(open(S+'an/fit.json')); vg=json.load(open(S+'build/vidgeom.json')); misc=json.load(open(S+'build/misc.json')); wb=json.load(open(S+'build/wallet_blur.json'))
def img(name,a,b,src=None):
    f_=fit[name]; return dict(src=src or f_['src'],x=f_['x'],y=f_['y'],w=f_['w'],h=f_['h'],**{'in':a,'out':b})
wall=img('wallet',380,398); wb2=dict(wb); wb2['grain']=6.0; wall['blur']=wb2
sx,sy,sw,sh=misc['scam']
spec=dict(frames=1358,main=S+'main/main.mov',segments=segs,
 title=dict(**{'in':0,'out':76},font=S+'fonts/TikTokSans-600.ttf',size=64,track=-0.5,stroke=3,
   lines=[dict(text='Side Hustles that',cx=534,baseline=275),dict(text='pay $200/hr',cx=498,baseline=344)],
   emoji=dict(char='💰',box=[best[1],best[2],best[3],best[4]],stroke=2)),
 captions=dict(font=S+'fonts/TikTokSans-500.ttf',size=59,track=-2.5,stroke=4,cx=540,baseline=981,cues=cl),
 images=[img('tiktok',170,198),img('dropship',199,224),dict(src=S+'build/scam.png',x=sx,y=sy,w=sw,h=sh,**{'in':225,'out':261}),
         wall,img('site',495,584),img('pay950',956,1016),img('pay1000',986,1014),img('earn',1040,1081)],
 stickers=[dict(src=S+'build/circle.png',x=misc['circle'][0],y=misc['circle'][1],**{'in':547,'out':584})],
 videos=[dict(src=U+'56c95e2a-ScreenRecording_12-13-2026_09-00-22_1.mp4',start=0.07,speed=2.0,w=vg['app']['w'],h=vg['app']['h'],x=vg['app']['x'],y=vg['app']['y'],
              crop=[vg['app']['x'],1032,vg['app']['w'],vg['app']['y']+vg['app']['h']-1032],**{'in':688,'out':955}),
         dict(src=U+'184d868f-not_influencers_take_1.mp4',start=0.0,speed=1.0,w=1080,h=608,x=0,y=1021,crop=[0,1021,1080,608],**{'in':1131,'out':1239})])
json.dump(spec,open(S+'build/spec.json','w'),indent=1,ensure_ascii=False)
for s in segs: print(s)
