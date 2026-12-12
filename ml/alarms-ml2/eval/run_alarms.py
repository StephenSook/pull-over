"""Warnings per alarm item (make_items.py), per po_sim build: run_alarms.py <items dir> <split>
name=po_sim,name=po_sim [ai]. A: song in the reference only; B: song mixed in; C: no reference."""
import json, subprocess, sys, collections, concurrent.futures as cf
D=sys.argv[1].rstrip('/')+'/'
split=sys.argv[2]; bins=dict(a.split('=',1) for a in sys.argv[3].split(',')); ai=len(sys.argv)>4 and sys.argv[4]=='ai'
items=[i for i in json.load(open(D+'items.json')) if i['split']==split]
def run(b,it):
    cmd=[bins[b],'--mic',D+it['name']+'.mic.wav','--onset','-1']+(['--ref',D+it['name']+'.ref.wav'] if it['ref'] else [])+(['--ai'] if ai else [])
    return json.loads(subprocess.run(cmd,capture_output=True,text=True).stdout.strip().splitlines()[-1])
jobs=[(b,it) for it in items for b in bins]
with cf.ThreadPoolExecutor(6) as ex: outs=list(ex.map(lambda a: run(*a), jobs))
agg=collections.defaultdict(collections.Counter)
per=collections.defaultdict(dict)
for (b,it),o in zip(jobs,outs):
    k=(b,it['cond'],it['kind']); agg[k]['items']+=1; agg[k]['warnings']+=o['warnings']; agg[k]['items_with']+=o['warnings']>0
    per[it['name']][b]=o['warnings']
for c in 'ABC':
    for kind in ('car','other'):
        print(split,'ai' if ai else 'dsp',c,kind,' | '.join(f"{b}: {agg[(b,c,kind)]['warnings']} warnings in {agg[(b,c,kind)]['items_with']}/{agg[(b,c,kind)]['items']}" for b in bins))
