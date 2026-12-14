import numpy as np, cv2, json
R=np.fromfile('an/ref.gray',np.uint8).reshape(-1,240,135).astype(np.int16); M=np.fromfile('an/main.gray',np.uint8).reshape(-1,240,135).astype(np.int16)
J=np.load('an/J.npy')
# wallet window: use neighbour offset 1004
for i in range(len(J)):
    if 12.6<=i/30<13.3: J[i]=i+1004
ev=[]
cap=[]
for i in range(len(R)):
    d=(np.abs(R[i]-M[J[i]])>25).astype(np.uint8)
    c=d[108:128].copy()  # caption band ~ y 864-1024 of 1920
    cap.append(c.mean())
    d[108:128]=0; d[:40]=0 if i>80 else d[:40]
    d=cv2.morphologyEx(d,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    n,l,st,_=cv2.connectedComponentsWithStats(d)
    big=[s for s in st[1:] if s[4]>60]
    if big:
        x0=min(s[0] for s in big); y0=min(s[1] for s in big); x1=max(s[0]+s[2] for s in big); y1=max(s[1]+s[3] for s in big)
        ev.append((i,int(x0*8),int(y0*8),int((x1-x0)*8),int((y1-y0)*8),int(sum(s[4] for s in big))))
    else: ev.append((i,0,0,0,0,0))
json.dump(ev,open('an/ov.json','w')); np.save('an/cap.npy',np.array(cap))
prev=None
for e in ev:
    key=(e[1]//40,e[2]//40,e[3]//40,e[4]//40) if e[5] else None
    if key!=prev: print(f"{e[0]/30:6.2f} f{e[0]:4d}  box x{e[1]} y{e[2]} w{e[3]} h{e[4]} area{e[5]}")
    prev=key
