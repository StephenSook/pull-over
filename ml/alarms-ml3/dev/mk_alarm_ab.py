# Lane PO-ML3 development only (seen data). Usage: ML3_DEV=<work folder> python3 -I mk_alarm_ab.py <work folder>/alarms
# a: clip (native level) in mic, song in ref; b: clip + song mixed (song 80 samples behind ref)
import csv, sys, numpy as np, wave, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]; RAW=ROOT/'ml/data/raw/alarm-ml2'; OUT=Path(sys.argv[1]); OUT.mkdir(exist_ok=True)
def rd(p):
    w=wave.open(str(p)); return np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(float)
def wr(p,a):
    a=np.clip(np.round(a),-32768,32767).astype('<i2'); w=wave.open(str(p),'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(a.tobytes()); w.close()
song=rd(ROOT/'ml/data/clean/own-music/late-drive_take1.wav')[:60*16000]
song=np.tile(song,3)
items=[]
srcs=[(r['split'],r['kind'],r['freesound_id'],RAW/f"freesound-{r['freesound_id']}-16k.wav") for r in csv.DictReader(open(ROOT/'ml/alarms-ml2/manifest.csv'))]
srcs+=[('counted','car',c,ROOT/f'ml/data/raw/car-alarm/freesound-{c}-16k.wav') for c in ('523685','733086')]
for i,(split,kind,fid,p) in enumerate(srcs):
    x=np.concatenate([np.zeros(32*1024),rd(p)]); n=len(x)//1024*1024; x=x[:n]
    off=80+ (i*7919*64)%(40*16000)
    ref=song[off:off+n]; ms=song[off-80:off-80+n]
    base=f'{split}_{kind}_{fid}'
    wr(OUT/f'{base}_C.mic.wav',x); items.append(dict(name=base+'_C',mic=base+'_C.mic.wav',ref=None,split=split,kind=kind,cond='C'))
    wr(OUT/f'{base}_a.mic.wav',x); wr(OUT/f'{base}_a.ref.wav',ref); items.append(dict(name=base+'_a',mic=base+'_a.mic.wav',ref=base+'_a.ref.wav',split=split,kind=kind,cond='a'))
    wr(OUT/f'{base}_b.mic.wav',x+ms); wr(OUT/f'{base}_b.ref.wav',ref); items.append(dict(name=base+'_b',mic=base+'_b.mic.wav',ref=base+'_b.ref.wav',split=split,kind=kind,cond='b'))
    # gate off with song mixed (REFGATE=0 b)
    items.append(dict(name=base+'_bOff',mic=base+'_b.mic.wav',ref=None,split=split,kind=kind,cond='bOff'))
json.dump(items,open(OUT/'items.json','w'),indent=0); print(len(items))
