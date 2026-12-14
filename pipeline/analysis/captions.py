import numpy as np, json, cv2, pytesseract
d='an/'
R=np.fromfile(d+'refband.gray',np.uint8).reshape(-1,96,1080); M=np.fromfile(d+'mainband.gray',np.uint8).reshape(-1,96,1080)
J=np.load(d+'J.npy').copy()
for i in range(len(J)):
    if 12.6<=i/30<13.3: J[i]=i+1004
def mask(i):
    df=np.abs(R[i].astype(int)-M[J[i]].astype(int))>45
    return df&(R[i]>190)
ms=[mask(i) for i in range(len(R))]
cues=[]; prev=None
for i,m in enumerate(ms):
    on=m.sum()>150
    if not on: prev=None; continue
    if prev is not None and (m&prev).sum()/((m|prev).sum()+1)>0.45: cues[-1][1]=i
    else: cues.append([i,i])
    prev=m
cues=[c for c in cues if c[1]-c[0]>=1]
out=[]
for a,b in cues:
    k=(a+b)//2; m=ms[k].astype(np.uint8)*255
    ys,xs=np.where(m>0)
    img=255-cv2.resize(m,None,fx=0.7,fy=0.7,interpolation=cv2.INTER_AREA)
    img=cv2.copyMakeBorder(img,20,20,20,20,cv2.BORDER_CONSTANT,value=255)
    txt=pytesseract.image_to_string(img,config='--psm 7').strip()
    out.append(dict(a=a,b=b,text=txt,x0=int(xs.min()),x1=int(xs.max()),y0=int(ys.min())+912,y1=int(ys.max())+912))
    print(f"{a/30:6.2f}-{(b+1)/30:6.2f}  [{txt}]  x{xs.min()}-{xs.max()} y{ys.min()+912}-{ys.max()+912}")
json.dump(out,open(d+'cues.json','w'),indent=0)
