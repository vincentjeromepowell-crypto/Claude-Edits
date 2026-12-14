import json, difflib, re, sys
R=json.load(open(sys.argv[1])); M=json.load(open(sys.argv[2]))
n=lambda w: re.sub(r'[^a-z0-9]','',w.lower())
sm=difflib.SequenceMatcher(None,[n(w['w']) for w in R],[n(w['w']) for w in M],autojunk=False)
pairs=[]
for a,b,size in sm.get_matching_blocks():
    for k in range(size): pairs.append((R[a+k],M[b+k]))
# group into runs of constant offset (= one source segment)
segs=[]
for r,m in pairs:
    off=m['s']-r['s']
    if segs and abs(off-segs[-1]['off'])<0.25 and r['s']-segs[-1]['re']<1.2:
        segs[-1].update(re=r['e'],me=m['e'],txt=segs[-1]['txt']+' '+r['w'])
    else: segs.append(dict(rs=r['s'],re=r['e'],ms=m['s'],me=m['e'],off=off,txt=r['w']))
for s in segs: print(f"ref {s['rs']:6.2f}-{s['re']:6.2f}  main {s['ms']:7.2f}-{s['me']:7.2f}  off {s['off']:7.2f}  {s['txt']}")
json.dump(segs,open(sys.argv[3],'w'))
