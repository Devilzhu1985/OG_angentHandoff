import json,sys
d=json.load(open(sys.argv[1],encoding='utf-8'))
print('outputs',json.dumps(d['outputs'])[:1500])
print('graphs',list(d['graphs'].keys()))
