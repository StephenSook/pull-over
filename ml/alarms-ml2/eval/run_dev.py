"""Two po_sim builds on the dev mixes of ml/sim_eval.py (build dev): run_dev.py <dev dir> <base
po_sim> <new po_sim> tune|check ai|dsp. Per group that differs: hits / near / early (positives,
first warning against the onset, K = 8) or warnings (song-alone negatives); then totals."""
import json, subprocess, sys, collections, concurrent.futures as cf
D=sys.argv[1].rstrip('/')+'/'
base,new,part,ai=sys.argv[2],sys.argv[3],sys.argv[4],sys.argv[5]=='ai'
items=[json.loads(l) for l in open(D+'items.jsonl')]
items=[i for i in items if i['part']==part and i.get('mode') in (None,'headroom')]
def run(b,it):
    on=it.get('onset',32) if it['kind']!='neg' else -1
    cmd=[b,'--mic',D+it['mic'],'--onset',str(on)]+(['--ref',D+it['ref']] if it.get('ref') else [])+(['--ai'] if ai else [])
    return json.loads(subprocess.run(cmd,capture_output=True,text=True).stdout.strip().splitlines()[-1])
jobs=[(b,it) for it in items for b in (base,new)]
with cf.ThreadPoolExecutor(6) as ex: outs=list(ex.map(lambda a: run(*a), jobs))
agg={base:collections.defaultdict(collections.Counter),new:collections.defaultdict(collections.Counter)}
for (b,it),o in zip(jobs,outs):
    key=(it['group'],it['kind'],it.get('ratio','-')); c=agg[b][key]; c['n']+=1
    if it['kind']!='neg':
        f=o['first_siren']; on=it.get('onset',32)
        if f is not None and f>=0:
            d=f-on
            if 0<=d<=8: c['hit']+=1
            elif -8<=d<0: c['near']+=1
            elif d< -8: c['early']+=1
    else:
        c['warn']+=o['warnings']; c['items_fa']+=o['warnings']>0
tot={base:collections.Counter(),new:collections.Counter()}
for key in sorted(agg[base],key=str):
    a=agg[base][key]; b=agg[new][key]
    for x in (base,new):
        for k,v in agg[x][key].items(): tot[x][(key[1]=='neg')*'neg_'+k]+=v
    if dict(a)!=dict(b): print(key,'base',dict(a),'new',dict(b))
print('TOTAL base',dict(tot[base])); print('TOTAL new ',dict(tot[new]))
