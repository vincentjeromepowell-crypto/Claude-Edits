import numpy as np, subprocess, json, sys
from PIL import Image, ImageDraw, ImageFont
S='/tmp/claude-0/s/984930115078/scratchpad/'
sp=json.load(open(S+'build/spec.json')); CM=np.array(sp['aroll_color'])
J=np.load(S+'an/J.npy')
def grab(f,t):
    p=subprocess.run(['ffmpeg','-v','error','-ss',f'{t:.4f}','-i',f,'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True).stdout
    return np.frombuffer(p,np.uint8).reshape(1920,1080,3)
FONT=S+'fonts/TikTokSans-standard.ttf'
def render(base,text,ax,size,track,stroke,cx,cy):
    f=ImageFont.truetype(FONT,size); f.set_variation_by_axes(ax)
    im=Image.fromarray(base.copy()); d=ImageDraw.Draw(im)
    ws=[d.textlength(ch,font=f) for ch in text]; tw=sum(ws)+track*(len(text)-1)
    for p in (0,1):
        x=cx-tw/2
        for ch,w in zip(text,ws):
            if p==0: d.text((x,cy),ch,font=f,fill='black',stroke_width=stroke,stroke_fill='black',anchor='ls')
            else: d.text((x,cy),ch,font=f,fill='white',anchor='ls')
            x+=w+track
    return np.asarray(im)
mode=sys.argv[1]
if mode=='cap':
    samples=[(9,"I'm thirty two"),(865,"Twenty to sixty"),(210,"It's not dropshipping,")]; box=(120,905,960,1012); cx=540; base_y=981
    P=dict(opsz=36,wdth=100,wght=500,size=59,track=-2.5,stroke=4,dy=0)
    grid=dict(opsz=[12,18,24,30,36],wdth=[85,90,95,100,105],wght=list(range(420,700,20)),size=[56,57,58,59,60,61,62],track=[-3.5,-3,-2.5,-2,-1.5,-1],stroke=[3,4,5],dy=[-2,-1,0,1,2])
else:
    samples=[(9,"Side Hustles that")]; box=(150,190,930,283); cx=534; base_y=275
    P=dict(opsz=36,wdth=100,wght=600,size=64,track=-0.5,stroke=3,dy=0)
    grid=dict(opsz=[12,24,36],wdth=[90,95,100,105,110],wght=list(range(480,720,20)),size=[60,61,62,63,64,65,66],track=[-1.5,-1,-0.5,0,0.5],stroke=[2,3,4],dy=[-2,-1,0,1,2])
data=[]
for fr,t in samples:
    R=grab(S+'ref/reference.mov',fr/30).astype(int); M=np.clip(grab(S+'main/main.mov',J[fr]/30)*CM[:,0]+CM[:,1],0,255).astype(np.uint8)
    data.append((R,M,t))
def score(P):
    e=0; x0,y0,x1,y1=box
    for R,M,t in data:
        o=render(M,t,[P['opsz'],P['wdth'],P['wght'],0],P['size'],P['track'],P['stroke'],cx,base_y+P['dy']).astype(int)
        e+=np.abs(o[y0:y1,x0:x1]-R[y0:y1,x0:x1]).mean()
    return e/len(data)
best=score(P); print('start',best,P)
for it in range(3):
    for k,vals in grid.items():
        for v in vals:
            Q=dict(P); Q[k]=v; s=score(Q)
            if s<best-1e-6: best,P=s,Q
        print(it,k,round(best,3),P,flush=True)
json.dump(P,open(S+f'build/font_{mode}.json','w'))
