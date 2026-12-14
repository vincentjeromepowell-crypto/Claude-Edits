import numpy as np, subprocess, json, sys
S='/tmp/claude-0/s/984930115078/scratchpad/'
sp=json.load(open(sys.argv[2])); out=sys.argv[1]
def load(f):
    p=subprocess.run(['ffmpeg','-v','error','-i',f,'-vf','fps=30,scale=540:960','-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True).stdout
    return np.frombuffer(p,np.uint8).reshape(-1,960,540,3)
a=load(S+'ref/reference.mov'); b=load(out)
def err(fr,box):
    x,y,w,h=[v//2 for v in box]; return float(np.abs(a[fr,y:y+h,x:x+w].astype(int)-b[fr,y:y+h,x:x+w].astype(int)).mean())
rows=[]
bg=[err(i,(0,0,1080,700)) for i in range(0,1358,10) if not i<=76]
rows.append(('A-roll (top area, no overlays)', np.median(bg)))
T=sp['title']; rows.append(('Title', np.mean([err(i,(150,190,780,170)) for i in range(T['in'],T['out']+1,3)])))
C=sp['captions']; ce=[err((c['in']+c['out'])//2,(150,900,780,110)) for c in C['cues']]; rows.append(('Captions (avg over cues)',np.mean(ce)))
worst=sorted(zip(ce,[c['text'] for c in C['cues']]))[-4:]
for o in sp['images']:
    rows.append((o['src'].split('/')[-1][:28], np.mean([err(i,(o['x'],o['y'],o['w'],o['h'])) for i in range(o['in'],o['out']+1,2)])))
for s in sp['stickers']:
    rows.append(('red circle', np.mean([err(i,(s['x'],s['y'],540,500)) for i in range(s['in'],s['out']+1,2)])))
for v in sp['videos']:
    c=v['crop']; rows.append((v['src'].split('/')[-1][:28], np.mean([err(i,tuple(c)) for i in range(v['in'],v['out']+1,2)])))
for r in rows: print(f'{r[0]:40s} {r[1]:5.2f}')
print('worst captions',[(round(e,1),t) for e,t in worst])
