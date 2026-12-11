# Amendment 2 sweep: train and val results (no held-out data)

Rule: ml/DATA-CARD.md, Amendment 2 (committed before any sweep training). Every number below comes from train and val data only:
FA_wd and FA_ad are leave-one-song-out song-alone false alarms (int8 model at its own T), val AUC is the int8 window ROC AUC on val windows with no synthetic audio, R12 is int8 item recall at T on 225 val siren items at -12 dB.
S = FA_loso - 0.5 x (R12 - R12_ref) - 0.5 x (AUC - AUC_ref), lower is better. Sweep trials use seed 7; the confirmation retrains the winner and B0 with seeds 8 and 9.
B0 is run 2's recipe retrained by the sweep code (GPU sampler), not the shipped run 2 model.
Outcome: the confirmation failed, so nothing new ships and run 2 stays. eval.py was not run for any sweep model.

Reference (shipped run 2, val, T = 4): AUC_ref 0.8891, R12_ref 0.6533.

| trial | params | FA_wd | FA_ad | FA_loso | val AUC | R12 | T | S | eligible | setting |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 5954 | 13/16 | 51/130 | 0.6024 | 0.8869 | 0.5733 | 8 | 0.6435 | no | B0 (run 2 recipe) |
| 1 | 18770 | 12/16 | 55/130 | 0.5865 | 0.8845 | 0.5956 | 15 | 0.6177 | no | {"channels": [16, 32, 48]} |
| 2 | 9746 | 13/16 | 50/130 | 0.5986 | 0.8836 | 0.5556 | 14 | 0.6502 | no | {"channels": [12, 24, 32]} |
| 3 | 5954 | 9/16 | 58/130 | 0.5043 | 0.8805 | 0.5867 | 9 | 0.5420 | no | {"neg": "more"} |
| 4 | 5954 | 6/16 | 56/130 | 0.4029 | 0.8741 | 0.5244 | 11 | 0.4748 | no | {"neg": "most"} |
| 5 | 5954 | 15/16 | 48/130 | 0.6534 | 0.8774 | 0.5289 | 15 | 0.7214 | no | {"spec": "light"} |
| 6 | 5954 | 13/16 | 41/130 | 0.5639 | 0.8730 | 0.5733 | 10 | 0.6120 | no | {"spec": "heavy"} |
| 7 | 5954 | 12/16 | 73/130 | 0.6558 | 0.8938 | 0.6444 | 3 | 0.6579 | yes | {"pitch_cents": 100, "stretch": 0.08} |
| 8 | 5954 | 9/16 | 47/130 | 0.4620 | 0.8732 | 0.5111 | 12 | 0.5411 | no | {"music_min_db": -9} |
| 9 | 5954 | 11/16 | 60/130 | 0.5745 | 0.8829 | 0.5333 | 11 | 0.6376 | no | {"level": [-52, -6]} |
| 10 | 5954 | 6/16 | 62/130 | 0.4260 | 0.8784 | 0.6089 | 11 | 0.4535 | no | {"dropout": 0.25} |
| 11 | 5954 | 12/16 | 48/130 | 0.5596 | 0.8833 | 0.5733 | 8 | 0.6025 | no | {"wd": 0.01} |
| 12 | 5954 | 10/16 | 77/130 | 0.6087 | 0.8720 | 0.5467 | 31 | 0.6705 | no | {"ls": 0.1} |
| 13 | 5954 | 13/16 | 54/130 | 0.6139 | 0.8935 | 0.5956 | 11 | 0.6406 | no | {"epochs": 90} |
| 14 | 5954 | 14/16 | 53/130 | 0.6413 | 0.8860 | 0.6356 | 9 | 0.6518 | yes | {"lr": 0.005} |
| 15 | 18770 | 9/16 | 83/130 | 0.6005 | 0.8948 | 0.7111 | 6 | 0.5688 | yes | {"channels": [16, 32, 48], "pitch_cents": 100, "stretch": 0.08, "neg": "most", "spec": "light", "dropout": 0.1, "ls": 0.05} |
| 16 | 13250 | 12/16 | 50/130 | 0.5673 | 0.8758 | 0.5244 | 7 | 0.6384 | no | {"channels": [12, 24, 48], "music_min_db": -12, "pitch_cents": 50, "stretch": 0.05, "neg": "more", "spec": "heavy", "wd": 0.001} |
| 17 | 14114 | 8/16 | 54/130 | 0.4577 | 0.8772 | 0.6133 | 1 | 0.4836 | no | {"channels": [16, 32, 32], "music_min_db": -12, "level": [-40, -14], "pitch_cents": 50, "stretch": 0.08, "neg": "more", "spec": "heavy", "ls": 0.05, "epochs": 40} |
| 18 | 18770 | 13/16 | 52/130 | 0.6062 | 0.8804 | 0.5778 | 20 | 0.6484 | no | {"channels": [16, 32, 48], "min_db": -18, "music_min_db": -18, "neg": "most", "spec": "heavy", "wd": 0.001, "ls": 0.1, "epochs": 40} |
| 19 | 18770 | 7/16 | 73/130 | 0.4995 | 0.8727 | 0.5111 | 6 | 0.5788 | no | {"channels": [16, 32, 48], "min_db": -18, "pitch_cents": 100, "stretch": 0.08, "neg": "most", "spec": "light", "wd": 0.001, "epochs": 40, "lr": 0.002} |
| 20 | 5954 | 13/16 | 61/130 | 0.6409 | 0.8583 | 0.5467 | 5 | 0.7096 | no | {"min_db": -12, "level": [-52, -6], "stretch": 0.08, "spec": "heavy", "dropout": 0.25} |
| 21 | 14114 | 11/16 | 80/130 | 0.6514 | 0.8960 | 0.6756 | 25 | 0.6369 | yes | {"channels": [16, 32, 32], "neg": "more", "dropout": 0.1, "ls": 0.05, "epochs": 90, "lr": 0.002} |
| 22 | 13250 | 7/16 | 65/130 | 0.4688 | 0.8883 | 0.6000 | 19 | 0.4958 | no | {"channels": [12, 24, 48], "min_db": -18, "level": [-40, -14], "pitch_cents": 50, "neg": "more", "spec": "light", "dropout": 0.1, "wd": 0.01, "ls": 0.1, "epochs": 40} |
| 23 | 13250 | 5/16 | 60/130 | 0.3870 | 0.8452 | 0.3600 | 3 | 0.5556 | no | {"channels": [12, 24, 48], "min_db": -12, "music_min_db": -12, "level": [-40, -14], "pitch_cents": 50, "stretch": 0.08, "neg": "more", "spec": "heavy", "dropout": 0.1, "wd": 0.001, "ls": 0.05, "epochs": 40, "lr": 0.002} |
| 24 | 5954 | 9/16 | 55/130 | 0.4928 | 0.8139 | 0.2622 | 12 | 0.7260 | no | {"min_db": -12, "music_min_db": -9, "pitch_cents": 100, "stretch": 0.05, "spec": "heavy", "ls": 0.05, "epochs": 40, "lr": 0.002} |
| 25 | 9746 | 10/16 | 72/130 | 0.5894 | 0.8649 | 0.5067 | 10 | 0.6748 | no | {"channels": [12, 24, 32], "min_db": -18, "music_min_db": -12, "pitch_cents": 100, "stretch": 0.08, "spec": "heavy", "dropout": 0.25, "ls": 0.1} |
| 26 | 18770 | 6/16 | 88/130 | 0.5260 | 0.8982 | 0.7333 | 3 | 0.4814 | yes | {"channels": [16, 32, 48], "min_db": -18, "music_min_db": -18, "level": [-40, -14], "pitch_cents": 100, "stretch": 0.05, "neg": "most", "dropout": 0.25, "wd": 0.01, "ls": 0.05, "epochs": 40, "lr": 0.005} |
| 27 | 5954 | 7/16 | 61/130 | 0.4534 | 0.8372 | 0.4089 | 14 | 0.6015 | no | {"min_db": -18, "pitch_cents": 100, "neg": "most", "spec": "heavy", "dropout": 0.1, "wd": 0.01, "ls": 0.05, "epochs": 90, "lr": 0.002} |
| 28 | 14114 | 13/16 | 52/130 | 0.6062 | 0.8754 | 0.6267 | 4 | 0.6265 | no | {"channels": [16, 32, 32], "music_min_db": -18, "level": [-52, -6], "stretch": 0.05, "neg": "most", "spec": "heavy", "dropout": 0.25, "wd": 0.001, "epochs": 90, "lr": 0.002} |
| 29 | 14114 | 12/16 | 65/130 | 0.6250 | 0.8852 | 0.6222 | 14 | 0.6425 | no | {"channels": [16, 32, 32], "min_db": -12, "music_min_db": -18, "level": [-40, -14], "pitch_cents": 100, "neg": "more", "spec": "heavy", "ls": 0.05} |
| 30 | 9746 | 4/16 | 77/130 | 0.4212 | 0.8847 | 0.6533 | 9 | 0.4234 | yes | {"channels": [12, 24, 32], "min_db": -18, "music_min_db": -18, "level": [-52, -6], "pitch_cents": 100, "stretch": 0.08, "neg": "most", "spec": "light", "dropout": 0.25, "ls": 0.05, "epochs": 90, "lr": 0.002} |
| 31 | 14114 | 9/16 | 51/130 | 0.4774 | 0.8824 | 0.6267 | 15 | 0.4941 | no | {"channels": [16, 32, 32], "min_db": -12, "music_min_db": -12, "level": [-40, -14], "pitch_cents": 50, "stretch": 0.08, "wd": 0.001, "ls": 0.1, "lr": 0.002} |

Trials finished: 32 of 32. Winner: 30.

Confirmation (means over seeds 7, 8, 9):
- winner 30: FA_loso 0.5862, AUC 0.8834, R12 0.6237
- B0: FA_loso 0.6075, AUC 0.8766, R12 0.4978
- condition 1 (FA_loso <= 0.75 x B0 and <= B0 - 0.05): FAIL
- condition 2 (AUC >= AUC_ref - 0.005 and R12 >= R12_ref - 0.02): FAIL
- ship: NO, run 2 stays
  - trial 30 seed 7: FA_wd 4/16, FA_ad 77/130, FA_loso 0.4212, AUC 0.8847, R12 0.6533, T 9
  - trial 30 seed 8: FA_wd 12/16, FA_ad 84/130, FA_loso 0.6981, AUC 0.8870, R12 0.6044, T 0
  - trial 30 seed 9: FA_wd 10/16, FA_ad 85/130, FA_loso 0.6394, AUC 0.8785, R12 0.6133, T 4
  - trial 0 seed 7: FA_wd 13/16, FA_ad 51/130, FA_loso 0.6024, AUC 0.8869, R12 0.5733, T 8
  - trial 0 seed 8: FA_wd 13/16, FA_ad 61/130, FA_loso 0.6409, AUC 0.8706, R12 0.4533, T 12
  - trial 0 seed 9: FA_wd 13/16, FA_ad 45/130, FA_loso 0.5793, AUC 0.8723, R12 0.4667, T 15

Estimated Modal cost of every call so far (smoke included): $3.680.

Real Modal cost (metered, `modal billing report`, read 2026-12-10 20:06 EST): $3.32 in all (two smoke runs $0.027, sweep $2.82, confirmation $0.47). The guard's estimate was $3.68 (it adds 60 s of boot per call).
