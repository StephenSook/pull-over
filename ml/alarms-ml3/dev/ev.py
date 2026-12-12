# Lane PO-ML3 development only (seen data). Usage: ML3_DEV=<work folder> python3 -I ev.py <po_sim> <label> [sets]
"""Dev evaluator: ev.py <po_sim> <label>  -> writes $S/res/<label>.jsonl (cached)"""
import json, subprocess, sys, os, concurrent.futures as cf
from pathlib import Path
S=Path(os.environ['ML3_DEV']); ROOT=Path(__file__).resolve().parents[3]
binp, label = sys.argv[1], sys.argv[2]
sets = sys.argv[3].split(',') if len(sys.argv)>3 else ['alarms','dev','fresh_ml']
jobs=[]
for st in sets:
    if st=='alarms':
        d=S/'alarms'
        for it in json.load(open(d/'items.json')):
            for ai in (0,1):
                jobs.append(dict(set='alarms',d=str(d),mic=it['mic'],ref=it['ref'],onset=-1,ai=ai,name=it['name'],grp=it['cond']+'_'+it['kind'],split=it['split'],kind='neg'))
    else:
        d=ROOT/'ml/data/sim'/st
        for it in (json.loads(l) for l in open(d/'items.jsonl')):
            if it.get('mode') not in (None,'headroom'): continue
            if it.get('air'): continue
            on=it.get('onset',32) if it['kind']!='neg' else -1
            for ai in (0,1):
                jobs.append(dict(set=st,d=str(d),mic=it['mic'],ref=it.get('ref'),onset=on,ai=ai,name=it['name'],grp=it['group']+'_'+it['kind'],split=it['part'],kind=it['kind']))
                if it['kind'] in ('alone',) or it['group'] in ('song','siren_song') and it['kind']=='pos' and ai==0:
                    pass
                if it['kind']=='alone':  # gate off: siren alone, no stereo
                    jobs.append(dict(set=st,d=str(d),mic=it['mic'],ref=None,onset=on,ai=ai,name=it['name'],grp='aloneNoRef_alone',split=it['part'],kind='alone'))
def run(j):
    cmd=[binp,'--mic',j['d']+'/'+j['mic'],'--onset',str(j['onset']),'--hop','8']+(['--ref',j['d']+'/'+j['ref']] if j['ref'] else [])+(['--ai'] if j['ai'] else [])
    p=subprocess.run(cmd,capture_output=True,text=True)
    o=json.loads(p.stdout.strip().splitlines()[-1]); return {**{k:v for k,v in j.items() if k!='d'},'first':o['first_siren'],'warnings':o['warnings']}
out=S/'res'/f'{label}.jsonl'; out.parent.mkdir(exist_ok=True)
with cf.ThreadPoolExecutor(10) as ex, open(out,'w') as f:
    for r in ex.map(run,jobs): f.write(json.dumps(r)+'\n')
print(len(jobs),'->',out)
