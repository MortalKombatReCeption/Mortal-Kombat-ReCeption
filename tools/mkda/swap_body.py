import sys; sys.path[:0]=['tools/mkda','tools/ssf']
import ces, mkd_model
tmpl, src, base, out, texmap = sys.argv[1:6]
skel = '--old' not in sys.argv
parts = '--body-parts' in sys.argv
tex_map = {}
for ln in open(texmap):
    if '=' in ln and not ln.strip().startswith('#'):
        a, b = [x.strip() for x in ln.split('=', 1)]; tex_map[a] = b
T = ces.top_chunks(open(tmpl,'rb').read()); Sx = ces.top_chunks(open(src,'rb').read())
d = open(base,'rb').read(); B = ces.top_chunks(d)
repl = {}
for ci in (0, 1):
    cmap = {k: v for k, v in tex_map.items() if ':' not in k}
    cmap.update({k.split(':',1)[1]: v for k, v in tex_map.items() if k.startswith('%d:' % ci)})
    body, info = mkd_model.build_item(ces.nested_items(T[ci][1])[1][1][2], (lambda it: it[mkd_model.body_item(it)][2])(ces.nested_items(Sx[ci][1])[1]), cmap, src_skeleton=skel, body_parts=parts)
    cur = ces.nested_items(B[ci][1])[1][1][2]
    print('chunk', ci, 'same as base:', body == cur, len(body), len(cur))
    repl[ci] = mkd_model.rebuild_section(B[ci][1], {1: body})
open(out,'wb').write(mkd_model.rebuild_ssf(d, repl)); print('wrote', out)
