import sys,struct; sys.path[:0]=['tools/ssf','tools/mkda']
import ces
def load(c):
    h=struct.unpack_from('<8I',c,0); nfunc,code,nsz,s4c,dsz,s58,nproc,datasz=h
    p=0x20; funcs=[struct.unpack_from('<3I',c,p+12*i) for i in range(nfunc)]; p+=12*nfunc
    procs=[struct.unpack_from('<4I',c,p+16*i) for i in range(nproc)]; p+=16*nproc
    names=c[p:p+nsz]; p+=nsz; s4=c[p:p+s4c]; p+=s4c; desc=c[p:p+dsz]; p+=dsz; data=c[p:p+datasz]; p+=datasz; code=c[p:p+code]
    nm=lambda o: names[o-1:].split(b'\0')[0].decode('latin1') if o else ''
    return dict(h=h,funcs=[(nm(a),b,x) for a,b,x in funcs],procs=[(nm(a),b,x,y) for a,b,x,y in procs],s4=s4,desc=desc,data=data,code=code,names=names)
def desc_at(m,off):
    d=m['desc'][off-1:]
    size=struct.unpack_from('<I',d,0)[0]; nf=d[4]; types=list(d[5:5+nf])
    return size,types
def show_proc(m,name,limit=60):
    for n,b,x,y in m['procs']:
        if n==name:
            size,types=desc_at(m,b)
            words=struct.unpack_from('<%dI'%min(limit,len(m['data'])//4-x),m['data'],4*x)
            return size,types,y,words
