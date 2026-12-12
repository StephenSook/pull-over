"""Alarm negatives for the train and dev splits of ml/alarms-ml2 (never heldout): per clip,
 A: the clip in the mic, a song in the reference only (the stereo plays, not heard);
 B: the clip at 0 dB under the song in the mic, the song in the reference (MIXED path);
 C: the clip in the mic, no reference (no stereo).
Songs: windows-down_take1 for train, windows-down_take2 for dev. Run from the repo root:
  ml/.venv/bin/python -I ml/alarms-ml2/eval/make_items.py <data dir (ml/data)> <out dir>"""
import sys, csv, json
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'ml'))
import sim_eval as se
DATA=Path(sys.argv[1]); RAW=DATA/'raw'/'alarm-ml2'; OUT=Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
SONGS={'train':'windows-down_take1','dev':'windows-down_take2'}
items=[]
for r in csv.DictReader(open(ROOT/'ml'/'alarms-ml2'/'manifest.csv')):
    if r['split']=='heldout': continue
    x=se.read_wav(RAW/f"freesound-{r['freesound_id']}-16k.wav")
    song=se.read_wav((DATA/'clean'/'own-music')/(SONGS[r['split']]+'.wav'))
    n=(len(x)//se.B+1)*se.B; x=np.pad(x,(0,n-len(x)))
    off=se.DELAY+20000
    song=np.tile(song, (off+n)//len(song)+2)
    mic_song,ref_song=se.song_window(song,off,n)
    gx=se.gain_to(x,se.SONG_DB); gs=se.gain_to(mic_song,se.SONG_DB)
    def save(name,mic,ref):
        c=min(1.0,0.99/max(np.abs(mic).max(),1e-9),0.99/max(np.abs(ref).max(),1e-9) if ref is not None else 1.0)
        se.write_wav(OUT/f'{name}.mic.wav',mic*c,False)
        if ref is not None: se.write_wav(OUT/f'{name}.ref.wav',ref*c,False)
    base=f"{r['split']}_{r['kind']}_{r['freesound_id']}"
    save(base+'_A',gx*x,gs*ref_song); items.append({'name':base+'_A','cond':'A','split':r['split'],'kind':r['kind'],'ref':True})
    save(base+'_B',gs*mic_song+gx*x,gs*ref_song); items.append({'name':base+'_B','cond':'B','split':r['split'],'kind':r['kind'],'ref':True})
    save(base+'_C',gx*x,None); items.append({'name':base+'_C','cond':'C','split':r['split'],'kind':r['kind'],'ref':False})
json.dump(items,open(OUT/'items.json','w'))
print(len(items))
