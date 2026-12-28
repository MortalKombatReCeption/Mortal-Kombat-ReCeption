import sys,struct; sys.path[:0]=[sys.argv[0].rsplit('/',1)[0] if '/' in sys.argv[0] else '.','tools/ssf']
def decode_proc(m,name,maxinst=4):
    procs=m['procs']
    for idx,(n,b,x,y) in enumerate(procs):
        if n==name: break
    else: return None
    d=m['desc'][b:]
    nf=d[3]; types=list(d[4:4+nf])
    out=[]
    w=x
    for inst in range(min(y,maxinst)):
        row=[]
        for t in types:
            v=struct.unpack_from('<I',m['data'],4*w)[0]; w+=1
            if t==4 and v: row.append('"%s"'%m['s4'][v-1:v+40].split(b'\0')[0].decode('latin1'))
            elif t==0x85 and v: row.append('&'+(procs[v-1][0] if v-1<len(procs) else '?%d'%v))
            elif t==6 and v: row.append('native%d'%v)
            elif t==2: row.append('%g'%struct.unpack('<f',struct.pack('<I',v))[0])
            else: row.append(hex(v))
        out.append(row)
    return types,out
