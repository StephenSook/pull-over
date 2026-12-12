# Lane PO-ML3 development only (seen data). Usage: ML3_DEV=<work folder> python3 -I cmp.py <labelA> <labelB> [v]
"""cmp.py <labelA> <labelB>: per group hits/early/warnings; list items that changed"""
import os, json, sys, collections
from pathlib import Path
S=Path(os.environ['ML3_DEV'])
def load(l): return {(r['set'],r['name'],r['grp'],r['ai']):r for r in map(json.loads,open(S/'res'/f'{l}.jsonl'))}
A,B=load(sys.argv[1]),load(sys.argv[2]); verbose=len(sys.argv)>3
def oc(r):
    if r['kind']=='neg': return ('fa',r['warnings'])
    f=r['first']
    if f is None or f<0: return ('miss',0)
    d=f-r['onset']
    return ('hit',1) if 0<=d<=8 else (('early',1) if d< -8 else ('miss',0))
agg=collections.defaultdict(lambda: collections.Counter())
changes=[]
for k in A:
    a,b=A[k],B[k]; key=(k[0],a['split'] if k[0]!='alarms' else 'all',a['grp'],'ai' if k[3] else 'dsp')
    for lab,r in (('A',a),('B',b)):
        o,v=oc(r); c=agg[key]; c[lab+'n']+=1
        if o=='fa': c[lab+'fa']+=v; c[lab+'faitems']+=v>0
        elif o=='hit': c[lab+'hit']+=1
        elif o=='early': c[lab+'early']+=1
    if oc(a)!=oc(b) or (a['kind']!='neg' and a['first']!=b['first']): changes.append((key,k[1],oc(a),oc(b),a['first'],b['first'],a['warnings'],b['warnings']))
for key in sorted(agg,key=str):
    c=agg[key]
    if c['Aindex']: pass
    if key[2].endswith('neg') or key[0]=='alarms':
        s=f"FA {c['Afa']}({c['Afaitems']}) -> {c['Bfa']}({c['Bfaitems']}) of {c['An']}"
    else:
        s=f"hit {c['Ahit']} -> {c['Bhit']} of {c['An']}  early {c['Aearly']}->{c['Bearly']}"
    flag='' if (c['Ahit'],c['Afa'],c['Aearly'])==(c['Bhit'],c['Bfa'],c['Bearly']) else '  *'
    print(key,s,flag)
tot=collections.Counter()
for key,c in agg.items():
    if key[0]=='alarms': tot['alarmFA_A']+=c['Afa']; tot['alarmFA_B']+=c['Bfa']
    elif key[2].endswith('neg'): tot['songFA_A']+=c['Afa']; tot['songFA_B']+=c['Bfa']
    else: tot['hit_A']+=c['Ahit']; tot['hit_B']+=c['Bhit']; tot['early_A']+=c['Aearly']; tot['early_B']+=c['Bearly']
print('TOTAL',dict(tot))
lost=[c for c in changes if c[2][0]=='hit' and c[3][0]!='hit']; gained=[c for c in changes if c[3][0]=='hit' and c[2][0]!='hit']
print('hits lost',len(lost),'gained',len(gained),'first-changed', sum(1 for c in changes if c[2][0]==c[3][0]=='hit'))
if verbose:
    for c in changes: print(' ',c)
