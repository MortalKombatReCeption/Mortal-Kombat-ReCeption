#!/usr/bin/env python3
"""Align MKDA and MKD script functions that share a name (all fighters) and learn the native
number mapping. usage: script_align.py <dir with MKDA artxbox/*.ssf> <out.pkl>  (run from repo root)
The pickle holds pairs {mkda_native: Counter(mkd_native)} and the decoded functions A (MKDA), B (MKD)."""
import sys,glob,collections,difflib,pickle,gc; sys.path[:0]=['tools/ssf','tools/mkda']
import ces, mko, mkda_vm
def mkd_all():
    out=collections.defaultdict(list)
    for path in sorted(glob.glob('orig/mkd/art/*.ssf')):
        d=open(path,'rb').read()
        if d[0x14:0x18]!=b'0.2\0': continue
        for k,c in ces.top_chunks(d):
            if c[:4]==b' CES' or len(c)<0x20: continue
            try: m=mko.parse(c)
            except Exception: continue
            if not m['funcs'] or m['hdr'][0]>3000 or m['hdr'][1]>len(c): continue
            for n,o,x in m['funcs']:
                try: out[n].append([(i[1],tuple(i[3])) for i in mko.instructions(m['code'],o) if i[1]])
                except Exception: pass
        del d; gc.collect()
    return out
def mkda_all(dirp):
    out=collections.defaultdict(list)
    for path in sorted(glob.glob(dirp+'/*.ssf')):
        d=open(path,'rb').read()
        try: tops=ces.top_chunks(d)
        except Exception: continue
        for k,c in tops:
            if k!=7: continue
            try: m=mkda_vm.parse(c)
            except Exception: continue
            for n,o in m['funcs']:
                try: out[n].append([(i[1],tuple(i[3])) for i in mkda_vm.instructions(m['code'],o) if i[1]])
                except Exception: pass
        del d; gc.collect()
    return out
B=mkd_all(); A=mkda_all(sys.argv[1])
pairs=collections.defaultdict(collections.Counter)
common=set(k for k in A if A[k])&set(k for k in B if B[k]); nal=0
for fn in common:
    a=A[fn][0]; b=B[fn][0]
    sm=difflib.SequenceMatcher(None,[x[1] for x in a],[y[1] for y in b],autojunk=False)
    for tag,i1,i2,j1,j2 in sm.get_opcodes():
        if tag=='equal':
            for i,j in zip(range(i1,i2),range(j1,j2)):
                if a[i][1] or True: pairs[a[i][0]][b[j][0]]+=1
    nal+=1
pickle.dump({'pairs':dict(pairs),'A':dict(A),'B':dict(B)},open(sys.argv[2],'wb'))
print('MKD funcs',len(B),'MKDA funcs',len(A),'common',len(common))
print('mkda natives mapped',len(pairs),'one-to-one',sum(1 for v in pairs.values() if len(v)==1))
used=collections.Counter(i[0] for fl in A.values() for f in fl for i in f)
print('mkda natives used anywhere',len(used),'by count covered %.1f%%'%(100*sum(c for n,c in used.items() if n in pairs)/sum(used.values())))
