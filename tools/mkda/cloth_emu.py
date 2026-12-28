# read DA cloth routines from a flat image of the DA executable (base 0x10000); made da_cloth.json
import struct,subprocess,re,json,sys
S = (sys.argv[1] if len(sys.argv) > 1 else '.').rstrip('/') + '/'   # folder holding da_flat.bin (flat image of DA's default.xbe at base 0x10000)
d=open(S+'da_flat.bin','rb').read(); B=0x10000
def rs(p):
    o=p-B
    if not 0<=o<len(d)-40: return None
    e=d.find(b'\0',o,o+40); t=d[o:e] if e>0 else b''
    return t.decode() if len(t)>2 and all(32<=c<127 for c in t) else None
u=lambda a:struct.unpack_from('<I',d,a-B)[0]
F={}
for a in range(0x243000,0x246900,4):
    w=struct.unpack_from('<8I',d,a-B)
    if 0x8080<=w[0]>>16<0x80ff and (w[0]&0xffff)<=1 and (w[1]==0 or rs(w[1])) and 0x237000<w[2]<0x23c000:
        n=rs(u(w[2]))
        if n and n.endswith('anims.sec'): F.setdefault(w[0]>>16,[]).append((a,rs(w[1]),n,w[7],w[0]&1))
_c={}
def code(fn):
    if fn not in _c:
        o=subprocess.run(['objdump','-D','-b','binary','-mi386','-Mintel','--adjust-vma=0x10000','--start-address=%#x'%fn,'--stop-address=%#x'%(fn+0x2000),S+'da_flat.bin'],capture_output=True,text=True).stdout.split('\n')[7:]
        L=[]
        for l in o:
            p=l.split('\t')
            if len(p)>=3: L.append((int(p[0].strip(' :'),16),' '.join(p[2].split()).split(' #')[0]))
            elif len(p)==2 and L: pass
        _c[fn]=(L,{a:i for i,(a,t) in enumerate(L)})
    return _c[fn]
f2i=lambda x:struct.unpack('<I',struct.pack('<f',x))[0]
i2f=lambda x:struct.unpack('<f',struct.pack('<I',x&0xffffffff))[0]
class Emu:
    def __init__(s):
        s.mem={}; s.objs=0x70000000; s.log=[]; s.depth=0; s.kind={}; s.esp=0x60000000; s.fp=[]; s.unk=set()
    def rd(s,a):
        if a in s.mem: return s.mem[a]
        if B<=a<B+len(d)-4 and a not in(0x3207f4,0x3207f8): return u(a)
        if a in (0x3207f4,0x3207f8): return 0x50000000 if a==0x3207f4 else 0x51000000
        return 0
    def new(s,k): s.objs+=0x1000; s.kind[s.objs]=k; return s.objs
    def call(s,fn,ret_eip=None):
        A=lambda i:s.rd(s.esp+4*i)
        H={0x3c680:('table',3),0x3a930:('cb',2),0xda920:('mat',2),0x3c7b0:('cyl',3),0x3cd40:('plane',8),0x3cce0:('cyl_add',2),0x3ce10:('plane_add',2),0x3ce60:('off_xz',3),0x3e0b0:('off',4),0x3cea0:('ground',2),0x3d0c0:('pt',4),0x43b70:('force',5),0x3dfd0:('force_id',5)}
        if fn in H:
            n,k=H[fn]; a=[A(i) for i in range(k)]
            if n in('cb','mat','cyl','plane'): r=s.new(n); s.log.append((n,r,a[1:])); return r
            s.log.append((n,0,a)); return 0
        if not (0x3c000<=fn<0x48000 or s.depth==0) or s.depth>3:
            s.unk.add(fn); return 0
        s.depth+=1; r=s.run(fn); s.depth-=1; return r
    def run(s,fn):
        L,ix=code(fn); R=dict(eax=0,ebx=0,ecx=0,edx=0,esi=0,edi=0,ebp=0); esp0=s.esp; pc=0; n=0; flag=0
        s.esp-=4
        def ea(x):
            m=re.search(r'\[(.*)\]',x)
            if not m: return int(re.search(r'ds:(0x[0-9a-f]+)',x).group(1),16)
            t=0
            for sg,e in re.findall(r'([+-]?)([^+-]+)',m.group(1)):
                v=1
                for q in e.split('*'): v*= s.esp if q=='esp' else R[q] if q in R else int(q,0)
                t+= -v if sg=='-' else v
            return t&0xffffffff
        def get(x):
            if x in R: return R[x]
            if x=='esp': return s.esp
            if 'PTR' in x or '[' in x or 'ds:' in x: return s.rd(ea(x))
            return int(x,16)&0xffffffff
        def put(x,v):
            v&=0xffffffff
            if x in R: R[x]=v
            elif x=='esp': s.esp=v
            else: s.mem[ea(x)]=v
        sg=lambda v:v-(1<<32) if v&0x80000000 else v
        while n<40000:
            n+=1; a,t=L[pc]; pc+=1; op,_,ar=t.partition(' '); q=ar.split(',') if ar else []
            if op=='push': v=get(q[0]); s.esp-=4; s.mem[s.esp]=v
            elif op=='pop': put(q[0],s.rd(s.esp)); s.esp+=4
            elif op=='mov': put(q[0],get(q[1]))
            elif op=='lea': put(q[0],ea(q[1]))
            elif op in('add','sub','and','or','xor','shl','shr','imul'):
                x,y=get(q[0]),get(q[1]); v={'add':x+y,'sub':x-y,'and':x&y,'or':x|y,'xor':x^y,'shl':x<<(y&31),'shr':x>>(y&31),'imul':x*(get(q[2]) if len(q)>2 else y) if len(q)<3 else get(q[1])*get(q[2])}[op]; put(q[0],v); flag=sg(v&0xffffffff)
            elif op=='inc': put(q[0],get(q[0])+1)
            elif op=='dec': put(q[0],get(q[0])-1)
            elif op=='cmp': flag=sg(get(q[0]))-sg(get(q[1]))
            elif op=='test': flag=sg(get(q[0])&get(q[1]))
            elif op=='call':
                R['eax']=s.call(int(q[0],16)) if q[0].startswith('0x') else 0
            elif op[0]=='j':
                ok={'jmp':1,'je':flag==0,'jne':flag!=0,'jl':flag<0,'jge':flag>=0,'jg':flag>0,'jle':flag<=0,'jb':flag<0,'jae':flag>=0,'jbe':flag<=0,'ja':flag>0}[op]
                if ok: pc=ix[int(q[0],16)]
            elif op=='fld': s.fp.append(i2f(get(q[0])))
            elif op=='fstp': put(q[0],f2i(s.fp.pop()))
            elif op=='fst': put(q[0],f2i(s.fp[-1]))
            elif op=='fadd': s.fp[-1]+=i2f(get(q[0]))
            elif op=='fsub': s.fp[-1]-=i2f(get(q[0]))
            elif op=='fmul': s.fp[-1]*=i2f(get(q[0]))
            elif op=='leave': s.esp=R['ebp']; R['ebp']=s.rd(s.esp); s.esp+=4
            elif op=='ret': break
            elif op in('nop','cdq'): pass
            else: raise Exception('%x %s'%(a,t))
        s.esp=esp0; return R['eax']
def ext(fn):
    e=Emu(); e.call(fn)
    r=lambda v:float('%.6g'%i2f(v))
    out=[]; ids={}
    for k,o,a in e.log:
        wr={x-o:v for x,v in e.mem.items() if o and 0<=x-o<0x1000}
        if k=='table': out.append(['table',[[u(a[1]+40*i)]+[r(u(a[1]+40*i+4+4*j)) for j in range(9)] for i in range(a[2])]])
        elif k=='cb':
            ids[o]=a[0]
            if wr: print('   link dropped',a[0],{hex(x):v for x,v in wr.items()})
        elif k=='mat':
            assert set(wr)<={0x18},wr
            if wr: out.append(['zbias',a[0],r(wr[0x18])])
        elif k=='cyl':
            assert set(wr)<={0x10,0x14,0x18},wr
            out.append(['cyl',a[0],r(a[1]),r(wr.get(0x10,0)),r(wr.get(0x14,0)),wr.get(0x18,0),[]]); ids[o]=out[-1]
        elif k=='plane':
            assert not wr,wr
            out.append(['plane',a[0]]+[r(x) for x in a[1:]]+[[]]); ids[o]=out[-1]
        elif k in('cyl_add','plane_add'):
            if a[0] and a[1] and a[0] in ids: ids[a[0]][-1].append(ids[a[1]])
        elif k in('off_xz','off','ground','pt'):
            if a[0]: out.append([k,ids[a[0]]]+[r(x) for x in a[1:]])
        elif k=='force': out.append([k,ids.get(a[1]),ids.get(a[2]),r(a[3]),r(a[4])])
        elif k=='force_id': out.append(['force',a[1],a[2],r(a[3]),r(a[4])])
    return out,e.unk
if __name__=='__main__':
    res={}
    for k,v in sorted(F.items()):
        for a,face,n,fn,alt in v:
            if not 0x11000<fn<0x231000: print(hex(k),n,face,'none'); continue
            try: o,unk=ext(fn)
            except Exception as ex: print(hex(k),n,face,'FAIL',repr(ex)); continue
            from collections import Counter
            print(hex(k),n,face,hex(fn),'rows',sum(len(x[1]) for x in o if x[0]=='table'),dict(Counter(x[0] for x in o)),'unk',[hex(x) for x in unk],'fn',{hex(x[5]) for x in o if x[0]=='cyl'})
            res['%x:%d'%(k,v.index((a,face,n,fn,alt)))]=o
    json.dump(res,open(S+'cloth.json','w'))
    print(ext(0x40870)[0])