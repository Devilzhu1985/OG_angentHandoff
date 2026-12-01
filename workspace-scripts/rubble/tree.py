import json,sys
d=json.load(open(sys.argv[1],encoding='utf-8'))
g=sys.argv[2]; start=sys.argv[3]; maxd=int(sys.argv[4]) if len(sys.argv)>4 else 12
G={n['id']:n for n in [x for k,v in d['graphs'].items() if k.split('.')[0].endswith(g) for x in v]}
seen=set()
def info(n):
    s=n['cls']
    for k in ('parameter_name','input_name','texture','material_function','r','const_a','const_b','default_value','sampler_type','code','constant','description'):
        if k in n and n[k] not in (None,'',0.0) : s+=f" {k}={str(n[k])[-70:]}"
    return s
def walk(i,dep,pin=''):
    n=G.get(i)
    if not n: print('  '*dep+f"[{pin}] ?{i}");return
    rep = i in seen
    print('  '*dep+f"[{pin}] {i}: {info(n)}"+(" (seen)" if rep else ""))
    if rep or dep>=maxd: return
    seen.add(i)
    for p,src in (n.get('in') or {}).items():
        if src: walk(src if isinstance(src,str) else src[0],dep+1,p)
walk(start,0)
