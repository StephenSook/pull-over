# DEVELOPMENT set, part 'check': what this lane was tuned and checked on, NOT held-out. ml/sim_eval.py run dev at lane 73bb118 (clean tree) and base c7c35fe, ml/sim_eval.py report --part check. Items: content sha256 in the line below. Host only, offline, counts in 64 ms blocks. Prototype, not for real-world use.

dev items content sha256: 18a6941f49d242cd71453e3147eefd0eedb3dfc38e55f2bca96d9763a9c8238a

### Siren under music: air_siren_song (hits within 8 blocks, Wilson 95%)

| code | gate | AI | mix | ref drop | +10 dB | +0 dB | -6 dB | -12 dB | -18 dB | all | early FA | median lead |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base | on | off | headroom | 0 | 0/0 | 0/13 (0%, 0 to 23) | 0/13 (0%, 0 to 23) | 0/0 | 0/0 | 0/26 (0%, 0 to 13) | 0 | - |
| lane | on | off | headroom | 0 | 0/0 | 5/13 (38%, 18 to 64) | 5/13 (38%, 18 to 64) | 0/0 | 0/0 | 10/26 (38%, 22 to 57) | 4 | 5 |
| base | on | on | headroom | 0 | 0/0 | 0/13 (0%, 0 to 23) | 0/13 (0%, 0 to 23) | 0/0 | 0/0 | 0/26 (0%, 0 to 13) | 0 | - |
| lane | on | on | headroom | 0 | 0/0 | 4/13 (31%, 13 to 58) | 4/13 (31%, 13 to 58) | 0/0 | 0/0 | 8/26 (31%, 17 to 50) | 8 | 6 |

### Siren under music: air_song (hits within 8 blocks, Wilson 95%)

| code | gate | AI | mix | ref drop | +10 dB | +0 dB | -6 dB | -12 dB | -18 dB | all | early FA | median lead |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base | on | off | headroom | 0 | 0/0 | 0/12 (0%, 0 to 24) | 0/12 (0%, 0 to 24) | 0/0 | 0/0 | 0/24 (0%, 0 to 14) | 0 | - |
| lane | on | off | headroom | 0 | 0/0 | 1/12 (8%, 1 to 35) | 1/12 (8%, 1 to 35) | 0/0 | 0/0 | 2/24 (8%, 2 to 26) | 8 | 6 |
| base | on | on | headroom | 0 | 0/0 | 0/12 (0%, 0 to 24) | 1/12 (8%, 1 to 35) | 0/0 | 0/0 | 1/24 (4%, 1 to 20) | 18 | 1 |
| lane | on | on | headroom | 0 | 0/0 | 0/12 (0%, 0 to 24) | 0/12 (0%, 0 to 24) | 0/0 | 0/0 | 0/24 (0%, 0 to 14) | 24 | - |

### Siren under music: siren_song (hits within 8 blocks, Wilson 95%)

| code | gate | AI | mix | ref drop | +10 dB | +0 dB | -6 dB | -12 dB | -18 dB | all | early FA | median lead |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base | off | off | clamp | 0 | 9/38 (24%, 13 to 39) | 2/38 (5%, 1 to 17) | 1/38 (3%, 0 to 13) | 0/38 (0%, 0 to 9) | 0/38 (0%, 0 to 9) | 12/190 (6%, 4 to 11) | 0 | 5 |
| lane | off | off | clamp | 0 | 9/38 (24%, 13 to 39) | 2/38 (5%, 1 to 17) | 1/38 (3%, 0 to 13) | 0/38 (0%, 0 to 9) | 0/38 (0%, 0 to 9) | 12/190 (6%, 4 to 11) | 0 | 5 |
| base | off | on | clamp | 0 | 9/38 (24%, 13 to 39) | 2/38 (5%, 1 to 17) | 1/38 (3%, 0 to 13) | 0/38 (0%, 0 to 9) | 0/38 (0%, 0 to 9) | 12/190 (6%, 4 to 11) | 0 | 5 |
| lane | off | on | clamp | 0 | 9/38 (24%, 13 to 39) | 2/38 (5%, 1 to 17) | 1/38 (3%, 0 to 13) | 0/38 (0%, 0 to 9) | 0/38 (0%, 0 to 9) | 12/190 (6%, 4 to 11) | 0 | 5 |
| base | on | off | clamp | 0 | 8/38 (21%, 11 to 36) | 5/38 (13%, 6 to 27) | 5/38 (13%, 6 to 27) | 5/38 (13%, 6 to 27) | 6/38 (16%, 7 to 30) | 29/190 (15%, 11 to 21) | 0 | 5 |
| lane | on | off | clamp | 0 | 14/38 (37%, 23 to 53) | 12/38 (32%, 19 to 47) | 12/38 (32%, 19 to 47) | 12/38 (32%, 19 to 47) | 10/38 (26%, 15 to 42) | 60/190 (32%, 25 to 38) | 0 | 5 |
| base | on | on | clamp | 0 | 9/38 (24%, 13 to 39) | 6/38 (16%, 7 to 30) | 6/38 (16%, 7 to 30) | 6/38 (16%, 7 to 30) | 7/38 (18%, 9 to 33) | 34/190 (18%, 13 to 24) | 0 | 5 |
| lane | on | on | clamp | 0 | 14/38 (37%, 23 to 53) | 12/38 (32%, 19 to 47) | 12/38 (32%, 19 to 47) | 13/38 (34%, 21 to 50) | 12/38 (32%, 19 to 47) | 63/190 (33%, 27 to 40) | 0 | 5 |
| base | off | off | headroom | 0 | 9/38 (24%, 13 to 39) | 2/38 (5%, 1 to 17) | 1/38 (3%, 0 to 13) | 0/38 (0%, 0 to 9) | 0/38 (0%, 0 to 9) | 12/190 (6%, 4 to 11) | 0 | 5 |
| lane | off | off | headroom | 0 | 9/38 (24%, 13 to 39) | 2/38 (5%, 1 to 17) | 1/38 (3%, 0 to 13) | 0/38 (0%, 0 to 9) | 0/38 (0%, 0 to 9) | 12/190 (6%, 4 to 11) | 0 | 5 |
| base | off | on | headroom | 0 | 9/38 (24%, 13 to 39) | 2/38 (5%, 1 to 17) | 1/38 (3%, 0 to 13) | 0/38 (0%, 0 to 9) | 0/38 (0%, 0 to 9) | 12/190 (6%, 4 to 11) | 0 | 5 |
| lane | off | on | headroom | 0 | 9/38 (24%, 13 to 39) | 2/38 (5%, 1 to 17) | 1/38 (3%, 0 to 13) | 0/38 (0%, 0 to 9) | 0/38 (0%, 0 to 9) | 12/190 (6%, 4 to 11) | 0 | 5 |
| base | on | off | headroom | 0 | 5/38 (13%, 6 to 27) | 5/38 (13%, 6 to 27) | 5/38 (13%, 6 to 27) | 5/38 (13%, 6 to 27) | 6/38 (16%, 7 to 30) | 26/190 (14%, 10 to 19) | 0 | 5 |
| lane | on | off | headroom | 0 | 14/38 (37%, 23 to 53) | 12/38 (32%, 19 to 47) | 12/38 (32%, 19 to 47) | 12/38 (32%, 19 to 47) | 10/38 (26%, 15 to 42) | 60/190 (32%, 25 to 38) | 0 | 5 |
| base | on | on | headroom | 0 | 7/38 (18%, 9 to 33) | 6/38 (16%, 7 to 30) | 6/38 (16%, 7 to 30) | 6/38 (16%, 7 to 30) | 7/38 (18%, 9 to 33) | 32/190 (17%, 12 to 23) | 0 | 5 |
| lane | on | on | headroom | 0 | 14/38 (37%, 23 to 53) | 12/38 (32%, 19 to 47) | 12/38 (32%, 19 to 47) | 13/38 (34%, 21 to 50) | 12/38 (32%, 19 to 47) | 63/190 (33%, 27 to 40) | 0 | 5 |
| base | on | off | headroom | 0.1 | 5/38 (13%, 6 to 27) | 4/38 (11%, 4 to 24) | 2/38 (5%, 1 to 17) | 2/38 (5%, 1 to 17) | 2/38 (5%, 1 to 17) | 15/190 (8%, 5 to 13) | 0 | 5 |
| lane | on | off | headroom | 0.1 | 12/38 (32%, 19 to 47) | 12/38 (32%, 19 to 47) | 8/38 (21%, 11 to 36) | 9/38 (24%, 13 to 39) | 6/38 (16%, 7 to 30) | 47/190 (25%, 19 to 31) | 2 | 5 |
| base | on | on | headroom | 0.1 | 7/38 (18%, 9 to 33) | 5/38 (13%, 6 to 27) | 2/38 (5%, 1 to 17) | 3/38 (8%, 3 to 21) | 3/38 (8%, 3 to 21) | 20/190 (11%, 7 to 16) | 0 | 6 |
| lane | on | on | headroom | 0.1 | 13/38 (34%, 21 to 50) | 13/38 (34%, 21 to 50) | 8/38 (21%, 11 to 36) | 10/38 (26%, 15 to 42) | 6/38 (16%, 7 to 30) | 50/190 (26%, 21 to 33) | 2 | 5 |

### Siren under music: song (hits within 8 blocks, Wilson 95%)

| code | gate | AI | mix | ref drop | +10 dB | +0 dB | -6 dB | -12 dB | -18 dB | all | early FA | median lead |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base | off | off | clamp | 0 | 7/37 (19%, 9 to 34) | 1/37 (3%, 0 to 14) | 1/37 (3%, 0 to 14) | 2/37 (5%, 1 to 18) | 2/37 (5%, 1 to 18) | 13/185 (7%, 4 to 12) | 15 | 6 |
| lane | off | off | clamp | 0 | 7/37 (19%, 9 to 34) | 1/37 (3%, 0 to 14) | 1/37 (3%, 0 to 14) | 2/37 (5%, 1 to 18) | 2/37 (5%, 1 to 18) | 13/185 (7%, 4 to 12) | 15 | 6 |
| base | off | on | clamp | 0 | 7/37 (19%, 9 to 34) | 1/37 (3%, 0 to 14) | 1/37 (3%, 0 to 14) | 2/37 (5%, 1 to 18) | 2/37 (5%, 1 to 18) | 13/185 (7%, 4 to 12) | 15 | 6 |
| lane | off | on | clamp | 0 | 7/37 (19%, 9 to 34) | 1/37 (3%, 0 to 14) | 1/37 (3%, 0 to 14) | 2/37 (5%, 1 to 18) | 2/37 (5%, 1 to 18) | 13/185 (7%, 4 to 12) | 15 | 6 |
| base | on | off | clamp | 0 | 8/37 (22%, 11 to 37) | 7/37 (19%, 9 to 34) | 7/37 (19%, 9 to 34) | 6/37 (16%, 8 to 31) | 6/37 (16%, 8 to 31) | 34/185 (18%, 13 to 25) | 0 | 6 |
| lane | on | off | clamp | 0 | 17/37 (46%, 31 to 62) | 17/37 (46%, 31 to 62) | 16/37 (43%, 29 to 59) | 15/37 (41%, 26 to 57) | 14/37 (38%, 24 to 54) | 79/185 (43%, 36 to 50) | 0 | 6 |
| base | on | on | clamp | 0 | 13/37 (35%, 22 to 51) | 13/37 (35%, 22 to 51) | 13/37 (35%, 22 to 51) | 13/37 (35%, 22 to 51) | 12/37 (32%, 20 to 49) | 64/185 (35%, 28 to 42) | 0 | 2 |
| lane | on | on | clamp | 0 | 19/37 (51%, 36 to 67) | 20/37 (54%, 38 to 69) | 20/37 (54%, 38 to 69) | 20/37 (54%, 38 to 69) | 18/37 (49%, 33 to 64) | 97/185 (52%, 45 to 60) | 5 | 3 |
| base | off | off | headroom | 0 | 8/37 (22%, 11 to 37) | 1/37 (3%, 0 to 14) | 1/37 (3%, 0 to 14) | 2/37 (5%, 1 to 18) | 2/37 (5%, 1 to 18) | 14/185 (8%, 5 to 12) | 15 | 8 |
| lane | off | off | headroom | 0 | 8/37 (22%, 11 to 37) | 1/37 (3%, 0 to 14) | 1/37 (3%, 0 to 14) | 2/37 (5%, 1 to 18) | 2/37 (5%, 1 to 18) | 14/185 (8%, 5 to 12) | 15 | 8 |
| base | off | on | headroom | 0 | 8/37 (22%, 11 to 37) | 1/37 (3%, 0 to 14) | 1/37 (3%, 0 to 14) | 2/37 (5%, 1 to 18) | 2/37 (5%, 1 to 18) | 14/185 (8%, 5 to 12) | 15 | 8 |
| lane | off | on | headroom | 0 | 8/37 (22%, 11 to 37) | 1/37 (3%, 0 to 14) | 1/37 (3%, 0 to 14) | 2/37 (5%, 1 to 18) | 2/37 (5%, 1 to 18) | 14/185 (8%, 5 to 12) | 15 | 8 |
| base | on | off | headroom | 0 | 7/37 (19%, 9 to 34) | 7/37 (19%, 9 to 34) | 7/37 (19%, 9 to 34) | 6/37 (16%, 8 to 31) | 5/37 (14%, 6 to 28) | 32/185 (17%, 13 to 23) | 0 | 6 |
| lane | on | off | headroom | 0 | 17/37 (46%, 31 to 62) | 17/37 (46%, 31 to 62) | 16/37 (43%, 29 to 59) | 15/37 (41%, 26 to 57) | 13/37 (35%, 22 to 51) | 78/185 (42%, 35 to 49) | 0 | 6 |
| base | on | on | headroom | 0 | 12/37 (32%, 20 to 49) | 12/37 (32%, 20 to 49) | 12/37 (32%, 20 to 49) | 12/37 (32%, 20 to 49) | 9/37 (24%, 13 to 40) | 57/185 (31%, 25 to 38) | 0 | 2 |
| lane | on | on | headroom | 0 | 20/37 (54%, 38 to 69) | 20/37 (54%, 38 to 69) | 20/37 (54%, 38 to 69) | 20/37 (54%, 38 to 69) | 17/37 (46%, 31 to 62) | 97/185 (52%, 45 to 60) | 3 | 3 |
| base | on | off | headroom | 0.1 | 6/37 (16%, 8 to 31) | 4/37 (11%, 4 to 25) | 4/37 (11%, 4 to 25) | 1/37 (3%, 0 to 14) | 0/37 (0%, 0 to 9) | 15/185 (8%, 5 to 13) | 0 | 6 |
| lane | on | off | headroom | 0.1 | 12/37 (32%, 20 to 49) | 11/37 (30%, 17 to 46) | 12/37 (32%, 20 to 49) | 3/37 (8%, 3 to 21) | 5/37 (14%, 6 to 28) | 43/185 (23%, 18 to 30) | 0 | 7 |
| base | on | on | headroom | 0.1 | 12/37 (32%, 20 to 49) | 9/37 (24%, 13 to 40) | 8/37 (22%, 11 to 37) | 3/37 (8%, 3 to 21) | 4/37 (11%, 4 to 25) | 36/185 (19%, 14 to 26) | 0 | 4 |
| lane | on | on | headroom | 0.1 | 17/37 (46%, 31 to 62) | 15/37 (41%, 26 to 57) | 16/37 (43%, 29 to 59) | 11/37 (30%, 17 to 46) | 9/37 (24%, 13 to 40) | 68/185 (37%, 30 to 44) | 0 | 5 |

### Siren alone (hits within 8 blocks)

| code | gate | AI | ref drop | hits | median lead |
|---|---|---|---|---|---|
| base | off | off | 0 | 23/75 (31%, 21 to 42) | 5 |
| lane | off | off | 0 | 23/75 (31%, 21 to 42) | 5 |
| base | off | on | 0 | 23/75 (31%, 21 to 42) | 5 |
| lane | off | on | 0 | 23/75 (31%, 21 to 42) | 5 |
| base | on | off | 0 | 12/75 (16%, 9 to 26) | 5 |
| lane | on | off | 0 | 31/75 (41%, 31 to 53) | 5 |
| base | on | on | 0 | 40/75 (53%, 42 to 64) | 3 |
| lane | on | on | 0 | 47/75 (63%, 51 to 73) | 2 |
| base | on | off | 0.1 | 15/75 (20%, 13 to 30) | 5 |
| lane | on | off | 0.1 | 29/75 (39%, 28 to 50) | 5 |
| base | on | on | 0.1 | 36/75 (48%, 37 to 59) | 3 |
| lane | on | on | 0.1 | 39/75 (52%, 41 to 63) | 2 |

### Songs alone (10 s items): items with a false alarm

| code | gate | AI | ref drop | siren_song | song | warnings raised |
|---|---|---|---|---|---|---|
| base | off | off | 0 | 3/19 (16%, 6 to 38) | 1/2 (50%, 9 to 91) | 4 |
| lane | off | off | 0 | 3/19 (16%, 6 to 38) | 1/2 (50%, 9 to 91) | 4 |
| base | off | on | 0 | 3/19 (16%, 6 to 38) | 1/2 (50%, 9 to 91) | 4 |
| lane | off | on | 0 | 3/19 (16%, 6 to 38) | 1/2 (50%, 9 to 91) | 4 |
| base | on | off | 0 | 0/19 (0%, 0 to 17) | 0/2 (0%, 0 to 66) | 0 |
| lane | on | off | 0 | 0/19 (0%, 0 to 17) | 0/2 (0%, 0 to 66) | 0 |
| base | on | on | 0 | 0/19 (0%, 0 to 17) | 0/2 (0%, 0 to 66) | 0 |
| lane | on | on | 0 | 0/19 (0%, 0 to 17) | 0/2 (0%, 0 to 66) | 0 |
| base | on | off | 0.1 | 0/19 (0%, 0 to 17) | 0/2 (0%, 0 to 66) | 0 |
| lane | on | off | 0.1 | 0/19 (0%, 0 to 17) | 0/2 (0%, 0 to 66) | 0 |
| base | on | on | 0.1 | 0/19 (0%, 0 to 17) | 1/2 (50%, 9 to 91) | 1 |
| lane | on | on | 0.1 | 0/19 (0%, 0 to 17) | 0/2 (0%, 0 to 66) | 0 |

### Air songs alone (20 s, the song 4800 samples late through a speaker stand-in): items with a false alarm, any time and from block 160 on

| code | gate | AI | any time | from block 160 |
|---|---|---|---|---|
| base | on | off | 0/2 (0%, 0 to 66) | 0/2 (0%, 0 to 66) |
| lane | on | off | 1/2 (50%, 9 to 91) | 1/2 (50%, 9 to 91) |
| base | on | on | 1/2 (50%, 9 to 91) | 1/2 (50%, 9 to 91) |
| lane | on | on | 2/2 (100%, 34 to 100) | 1/2 (50%, 9 to 91) |

