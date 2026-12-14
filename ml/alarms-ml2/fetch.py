#!/usr/bin/env python3
"""Fetch the non-siren alarm clips of ml/alarms-ml2/ (Freesound HQ previews, CC0 only).

  python3 -I ml/alarms-ml2/fetch.py ml/alarms-ml2/selection.txt <out.json>

For each id in the selection: reads the sound's page, keeps it only if its licence is CC0
1.0 alone, no tag names a siren, police, ambulance, emergency vehicle or fire engine, and an
HQ preview exists; downloads the preview into ml/data/raw/alarm-ml2/ (gitignored) and decodes
its first 60 s to 16 kHz mono PCM16 with ffmpeg. Writes what it found to <out.json>.
No login. Paced at about one request every 3 s.
"""
import urllib.request, re, time, html, json, hashlib, subprocess, sys, tempfile, wave
from pathlib import Path
UA={'User-Agent':'Mozilla/5.0 (research client)'}
D=Path(__file__).resolve().parents[1] / 'data' / 'raw' / 'alarm-ml2'
D.mkdir(parents=True, exist_ok=True)
rows=[]
for line in open(sys.argv[1]):
    if line.startswith('#') or not line.strip(): continue
    kind,i=line.split()
    url=f'https://freesound.org/s/{i}/'
    try:
        r=urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=30); h=r.read().decode('utf8','replace'); page=r.geturl()
    except Exception as e:
        rows.append({'id':i,'kind':kind,'error':f'page {e}'}); print(i,'page error',e); time.sleep(3); continue
    lic=re.findall(r'creativecommons\.org/(publicdomain/zero/1\.0|licenses/[a-z\-]+/[\d.]+)',h)
    tags=sorted(set(t.lower() for t in re.findall(r'/browse/tags/([^/"]+)/',h)))
    prev=re.findall(r'https://cdn\.freesound\.org/previews/\d+/'+i+r'_\d+-hq\.mp3',h)
    title=re.search(r'<meta property="og:title" content="([^"]*)"',h)
    m=re.search(r'/people/([^/"]+)/sounds/'+i,page) or re.search(r'/people/([^/"]+)/sounds/'+i+'/',h)
    row={'id':i,'kind':kind,'page':page,'title':html.unescape(title.group(1)) if title else '','user':m.group(1) if m else '',
         'license':sorted(set(lic)),'tags':tags,'preview':prev[0] if prev else ''}
    bad=[t for t in tags if any(w in t for w in ('siren','police','ambulance','emergency-vehicle','firetruck','fire-truck','fire-engine'))]
    if row['license']!=['publicdomain/zero/1.0']: row['excluded']='licence is not CC0 only'
    elif bad: row['excluded']='siren-like tag: '+','.join(bad)
    elif not prev: row['excluded']='no hq preview found'
    else:
        time.sleep(2)
        mp3=urllib.request.urlopen(urllib.request.Request(prev[0],headers=UA),timeout=60).read()
        if mp3[:3]!=b'ID3' and not (len(mp3)>=2 and mp3[0]==0xFF and (mp3[1]&0xE0)==0xE0): row['excluded']='download is not an mp3'
        else:
            with tempfile.TemporaryDirectory(dir=D) as tmp:
                p=Path(tmp) / f'freesound-{i}-hq.mp3'
                w=Path(tmp) / f'freesound-{i}-16k.wav'
                p.write_bytes(mp3)
                rc=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(p),'-ac','1','-ar','16000','-t','60','-c:a','pcm_s16le',str(w)]).returncode
                try:
                    if rc:
                        raise wave.Error(f'ffmpeg rc {rc}')
                    with wave.open(str(w),'rb') as audio:
                        frames=audio.getnframes()
                        if audio.getparams()[:3]!=(1,2,16000) or not frames or len(audio.readframes(frames))!=2*frames:
                            raise wave.Error('expected nonempty mono PCM16 at 16 kHz')
                except (wave.Error,EOFError,OSError) as e:
                    row['error']=f'decode failed: {e}'
                else:
                    row['mp3_sha256']=hashlib.sha256(mp3).hexdigest()
                    row['wav_sha256']=hashlib.sha256(w.read_bytes()).hexdigest()
                    row['wav_seconds']=round(frames/16000,2)
                    p.replace(D / p.name)
                    w.replace(D / w.name)
    rows.append(row); print(i,kind,row.get('error',row.get('excluded','ok')),row['title'][:50],row['license'])
    time.sleep(3)
json.dump(rows,open(sys.argv[2],'w'),indent=1)
if any('error' in row for row in rows):
    sys.exit(1)
