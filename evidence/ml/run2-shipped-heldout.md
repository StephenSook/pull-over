# Held-out results

Run `B_auc_m15`, epoch 49, 2630 held-out items. Offline, Python, these clips only.
Window rule: siren when int8 logit[1] - logit[0] > 4 (T chosen on val, see qparams.json; T = 0 is the first pre-registered rule). Float model: margin > 4 x s_logit.
Item rule: siren if any of 4 windows is positive. Audio column: real = sireNNet clips only; own song = our generated songs (ml/DATA-CARD.md section 3), split by song; SYNTHETIC = synthetic music placeholder, not evidence about real music.

## int8 model (as exported), item level, T = 4
| kind | ratio dB | n | hits | misses | false alarms | rate | Wilson 95% | audio |
|---|---|---|---|---|---|---|---|---|
| siren_alone | - | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | real |
| siren+traffic | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | real |
| siren+traffic | 0 | 87 | 84 | 3 | - | 0.966 | 0.903 to 0.988 | real |
| siren+traffic | -6 | 87 | 75 | 12 | - | 0.862 | 0.774 to 0.919 | real |
| siren+traffic | -12 | 87 | 58 | 29 | - | 0.667 | 0.562 to 0.757 | real |
| siren+traffic | -18 | 87 | 29 | 58 | - | 0.333 | 0.243 to 0.438 | real |
| siren+song | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+song | 0 | 87 | 84 | 3 | - | 0.966 | 0.903 to 0.988 | own song |
| siren+song | -6 | 87 | 82 | 5 | - | 0.943 | 0.872 to 0.975 | own song |
| siren+song | -12 | 87 | 71 | 16 | - | 0.816 | 0.722 to 0.884 | own song |
| siren+song | -18 | 87 | 59 | 28 | - | 0.678 | 0.574 to 0.767 | own song |
| siren+siren_song | 10 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | own song |
| siren+siren_song | 0 | 87 | 83 | 4 | - | 0.954 | 0.888 to 0.982 | own song |
| siren+siren_song | -6 | 87 | 80 | 7 | - | 0.920 | 0.843 to 0.960 | own song |
| siren+siren_song | -12 | 87 | 67 | 20 | - | 0.770 | 0.671 to 0.846 | own song |
| siren+siren_song | -18 | 87 | 48 | 39 | - | 0.552 | 0.447 to 0.652 | own song |
| siren+synth_music | 10 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | SYNTHETIC |
| siren+synth_music | 0 | 87 | 84 | 3 | - | 0.966 | 0.903 to 0.988 | SYNTHETIC |
| siren+synth_music | -6 | 87 | 82 | 5 | - | 0.943 | 0.872 to 0.975 | SYNTHETIC |
| siren+synth_music | -12 | 87 | 65 | 22 | - | 0.747 | 0.647 to 0.827 | SYNTHETIC |
| siren+synth_music | -18 | 87 | 29 | 58 | - | 0.333 | 0.243 to 0.438 | SYNTHETIC |
| traffic_alone | - | 63 | - | - | 9 | 0.143 | 0.077 to 0.250 | real |
| song_alone | - | 65 | - | - | 18 | 0.277 | 0.183 to 0.396 | own song |
| traffic+song | 10 | 63 | - | - | 8 | 0.127 | 0.066 to 0.231 | own song |
| traffic+song | 0 | 63 | - | - | 11 | 0.175 | 0.100 to 0.286 | own song |
| traffic+song | -6 | 63 | - | - | 10 | 0.159 | 0.089 to 0.268 | own song |
| traffic+song | -12 | 63 | - | - | 13 | 0.206 | 0.125 to 0.322 | own song |
| traffic+song | -18 | 63 | - | - | 15 | 0.238 | 0.150 to 0.356 | own song |
| traffic+synth_music | 10 | 63 | - | - | 7 | 0.111 | 0.055 to 0.212 | SYNTHETIC |
| traffic+synth_music | 0 | 63 | - | - | 10 | 0.159 | 0.089 to 0.268 | SYNTHETIC |
| traffic+synth_music | -6 | 63 | - | - | 9 | 0.143 | 0.077 to 0.250 | SYNTHETIC |
| traffic+synth_music | -12 | 63 | - | - | 10 | 0.159 | 0.089 to 0.268 | SYNTHETIC |
| traffic+synth_music | -18 | 63 | - | - | 8 | 0.127 | 0.066 to 0.231 | SYNTHETIC |
| synth_music_alone | - | 45 | - | - | 0 | 0.000 | 0.000 to 0.079 | SYNTHETIC |

## int8 model, item level, T = 0 (first pre-registered rule)
| kind | ratio dB | n | hits | misses | false alarms | rate | Wilson 95% | audio |
|---|---|---|---|---|---|---|---|---|
| siren_alone | - | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | real |
| siren+traffic | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | real |
| siren+traffic | 0 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | real |
| siren+traffic | -6 | 87 | 79 | 8 | - | 0.908 | 0.829 to 0.953 | real |
| siren+traffic | -12 | 87 | 68 | 19 | - | 0.782 | 0.684 to 0.855 | real |
| siren+traffic | -18 | 87 | 45 | 42 | - | 0.517 | 0.414 to 0.619 | real |
| siren+song | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+song | 0 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+song | -6 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+song | -12 | 87 | 79 | 8 | - | 0.908 | 0.829 to 0.953 | own song |
| siren+song | -18 | 87 | 67 | 20 | - | 0.770 | 0.671 to 0.846 | own song |
| siren+siren_song | 10 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | own song |
| siren+siren_song | 0 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | own song |
| siren+siren_song | -6 | 87 | 83 | 4 | - | 0.954 | 0.888 to 0.982 | own song |
| siren+siren_song | -12 | 87 | 79 | 8 | - | 0.908 | 0.829 to 0.953 | own song |
| siren+siren_song | -18 | 87 | 61 | 26 | - | 0.701 | 0.598 to 0.787 | own song |
| siren+synth_music | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | SYNTHETIC |
| siren+synth_music | 0 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | SYNTHETIC |
| siren+synth_music | -6 | 87 | 84 | 3 | - | 0.966 | 0.903 to 0.988 | SYNTHETIC |
| siren+synth_music | -12 | 87 | 71 | 16 | - | 0.816 | 0.722 to 0.884 | SYNTHETIC |
| siren+synth_music | -18 | 87 | 44 | 43 | - | 0.506 | 0.403 to 0.608 | SYNTHETIC |
| traffic_alone | - | 63 | - | - | 20 | 0.317 | 0.216 to 0.440 | real |
| song_alone | - | 65 | - | - | 27 | 0.415 | 0.304 to 0.537 | own song |
| traffic+song | 10 | 63 | - | - | 16 | 0.254 | 0.163 to 0.373 | own song |
| traffic+song | 0 | 63 | - | - | 16 | 0.254 | 0.163 to 0.373 | own song |
| traffic+song | -6 | 63 | - | - | 18 | 0.286 | 0.189 to 0.407 | own song |
| traffic+song | -12 | 63 | - | - | 18 | 0.286 | 0.189 to 0.407 | own song |
| traffic+song | -18 | 63 | - | - | 19 | 0.302 | 0.202 to 0.424 | own song |
| traffic+synth_music | 10 | 63 | - | - | 18 | 0.286 | 0.189 to 0.407 | SYNTHETIC |
| traffic+synth_music | 0 | 63 | - | - | 16 | 0.254 | 0.163 to 0.373 | SYNTHETIC |
| traffic+synth_music | -6 | 63 | - | - | 16 | 0.254 | 0.163 to 0.373 | SYNTHETIC |
| traffic+synth_music | -12 | 63 | - | - | 18 | 0.286 | 0.189 to 0.407 | SYNTHETIC |
| traffic+synth_music | -18 | 63 | - | - | 14 | 0.222 | 0.137 to 0.339 | SYNTHETIC |
| synth_music_alone | - | 45 | - | - | 0 | 0.000 | 0.000 to 0.079 | SYNTHETIC |

## float model, item level
| kind | ratio dB | n | hits | misses | false alarms | rate | Wilson 95% | audio |
|---|---|---|---|---|---|---|---|---|
| siren_alone | - | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | real |
| siren+traffic | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | real |
| siren+traffic | 0 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | real |
| siren+traffic | -6 | 87 | 75 | 12 | - | 0.862 | 0.774 to 0.919 | real |
| siren+traffic | -12 | 87 | 62 | 25 | - | 0.713 | 0.610 to 0.797 | real |
| siren+traffic | -18 | 87 | 36 | 51 | - | 0.414 | 0.316 to 0.519 | real |
| siren+song | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+song | 0 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+song | -6 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | own song |
| siren+song | -12 | 87 | 74 | 13 | - | 0.851 | 0.761 to 0.911 | own song |
| siren+song | -18 | 87 | 63 | 24 | - | 0.724 | 0.622 to 0.807 | own song |
| siren+siren_song | 10 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | own song |
| siren+siren_song | 0 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | own song |
| siren+siren_song | -6 | 87 | 83 | 4 | - | 0.954 | 0.888 to 0.982 | own song |
| siren+siren_song | -12 | 87 | 74 | 13 | - | 0.851 | 0.761 to 0.911 | own song |
| siren+siren_song | -18 | 87 | 57 | 30 | - | 0.655 | 0.551 to 0.747 | own song |
| siren+synth_music | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | SYNTHETIC |
| siren+synth_music | 0 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | SYNTHETIC |
| siren+synth_music | -6 | 87 | 83 | 4 | - | 0.954 | 0.888 to 0.982 | SYNTHETIC |
| siren+synth_music | -12 | 87 | 72 | 15 | - | 0.828 | 0.735 to 0.893 | SYNTHETIC |
| siren+synth_music | -18 | 87 | 41 | 46 | - | 0.471 | 0.370 to 0.575 | SYNTHETIC |
| traffic_alone | - | 63 | - | - | 13 | 0.206 | 0.125 to 0.322 | real |
| song_alone | - | 65 | - | - | 25 | 0.385 | 0.276 to 0.506 | own song |
| traffic+song | 10 | 63 | - | - | 11 | 0.175 | 0.100 to 0.286 | own song |
| traffic+song | 0 | 63 | - | - | 13 | 0.206 | 0.125 to 0.322 | own song |
| traffic+song | -6 | 63 | - | - | 14 | 0.222 | 0.137 to 0.339 | own song |
| traffic+song | -12 | 63 | - | - | 15 | 0.238 | 0.150 to 0.356 | own song |
| traffic+song | -18 | 63 | - | - | 15 | 0.238 | 0.150 to 0.356 | own song |
| traffic+synth_music | 10 | 63 | - | - | 12 | 0.190 | 0.112 to 0.304 | SYNTHETIC |
| traffic+synth_music | 0 | 63 | - | - | 11 | 0.175 | 0.100 to 0.286 | SYNTHETIC |
| traffic+synth_music | -6 | 63 | - | - | 14 | 0.222 | 0.137 to 0.339 | SYNTHETIC |
| traffic+synth_music | -12 | 63 | - | - | 16 | 0.254 | 0.163 to 0.373 | SYNTHETIC |
| traffic+synth_music | -18 | 63 | - | - | 13 | 0.206 | 0.125 to 0.322 | SYNTHETIC |
| synth_music_alone | - | 45 | - | - | 0 | 0.000 | 0.000 to 0.079 | SYNTHETIC |

## int8 model, window level
| kind | ratio dB | n | hits | misses | false alarms | rate | Wilson 95% | audio |
|---|---|---|---|---|---|---|---|---|
| siren_alone | - | 348 | 335 | 13 | - | 0.963 | 0.937 to 0.978 | real |
| siren+traffic | 10 | 348 | 333 | 15 | - | 0.957 | 0.930 to 0.974 | real |
| siren+traffic | 0 | 348 | 303 | 45 | - | 0.871 | 0.831 to 0.902 | real |
| siren+traffic | -6 | 348 | 251 | 97 | - | 0.721 | 0.672 to 0.766 | real |
| siren+traffic | -12 | 348 | 131 | 217 | - | 0.376 | 0.327 to 0.428 | real |
| siren+traffic | -18 | 348 | 41 | 307 | - | 0.118 | 0.088 to 0.156 | real |
| siren+song | 10 | 348 | 331 | 17 | - | 0.951 | 0.923 to 0.969 | own song |
| siren+song | 0 | 348 | 316 | 32 | - | 0.908 | 0.873 to 0.934 | own song |
| siren+song | -6 | 348 | 277 | 71 | - | 0.796 | 0.751 to 0.835 | own song |
| siren+song | -12 | 348 | 219 | 129 | - | 0.629 | 0.577 to 0.678 | own song |
| siren+song | -18 | 348 | 151 | 197 | - | 0.434 | 0.383 to 0.486 | own song |
| siren+siren_song | 10 | 348 | 326 | 22 | - | 0.937 | 0.906 to 0.958 | own song |
| siren+siren_song | 0 | 348 | 309 | 39 | - | 0.888 | 0.850 to 0.917 | own song |
| siren+siren_song | -6 | 348 | 273 | 75 | - | 0.784 | 0.738 to 0.824 | own song |
| siren+siren_song | -12 | 348 | 175 | 173 | - | 0.503 | 0.451 to 0.555 | own song |
| siren+siren_song | -18 | 348 | 102 | 246 | - | 0.293 | 0.248 to 0.343 | own song |
| siren+synth_music | 10 | 348 | 332 | 16 | - | 0.954 | 0.927 to 0.972 | SYNTHETIC |
| siren+synth_music | 0 | 348 | 316 | 32 | - | 0.908 | 0.873 to 0.934 | SYNTHETIC |
| siren+synth_music | -6 | 348 | 270 | 78 | - | 0.776 | 0.729 to 0.817 | SYNTHETIC |
| siren+synth_music | -12 | 348 | 156 | 192 | - | 0.448 | 0.397 to 0.501 | SYNTHETIC |
| siren+synth_music | -18 | 348 | 56 | 292 | - | 0.161 | 0.126 to 0.203 | SYNTHETIC |
| traffic_alone | - | 252 | - | - | 13 | 0.052 | 0.030 to 0.086 | real |
| song_alone | - | 260 | - | - | 38 | 0.146 | 0.108 to 0.194 | own song |
| traffic+song | 10 | 252 | - | - | 14 | 0.056 | 0.033 to 0.091 | own song |
| traffic+song | 0 | 252 | - | - | 23 | 0.091 | 0.062 to 0.133 | own song |
| traffic+song | -6 | 252 | - | - | 24 | 0.095 | 0.065 to 0.138 | own song |
| traffic+song | -12 | 252 | - | - | 31 | 0.123 | 0.088 to 0.169 | own song |
| traffic+song | -18 | 252 | - | - | 33 | 0.131 | 0.095 to 0.178 | own song |
| traffic+synth_music | 10 | 252 | - | - | 11 | 0.044 | 0.025 to 0.076 | SYNTHETIC |
| traffic+synth_music | 0 | 252 | - | - | 16 | 0.063 | 0.039 to 0.101 | SYNTHETIC |
| traffic+synth_music | -6 | 252 | - | - | 14 | 0.056 | 0.033 to 0.091 | SYNTHETIC |
| traffic+synth_music | -12 | 252 | - | - | 20 | 0.079 | 0.052 to 0.119 | SYNTHETIC |
| traffic+synth_music | -18 | 252 | - | - | 21 | 0.083 | 0.055 to 0.124 | SYNTHETIC |
| synth_music_alone | - | 180 | - | - | 0 | 0.000 | 0.000 to 0.021 | SYNTHETIC |

## int8 false alarms per song take (no siren added)
Held-out takes are pinned in ml/heldout-music.sha256. Val takes are NOT held-out evidence: val picked the epoch and each val song also has a take in training.
| split | take | siren sound in song | kind | items | item false alarms | Wilson 95% | windows | window false alarms |
|---|---|---|---|---|---|---|---|---|
| heldout | city-lights-siren_take1 | yes | song_alone | 15 | 3 | 0.070 to 0.452 | 60 | 9 |
| heldout | city-lights-siren_take1 | yes | traffic+song | 80 | 17 | 0.137 to 0.314 | 320 | 35 |
| heldout | city-lights-siren_take2 | yes | song_alone | 14 | 7 | 0.268 to 0.732 | 56 | 19 |
| heldout | city-lights-siren_take2 | yes | traffic+song | 40 | 14 | 0.221 to 0.505 | 160 | 45 |
| heldout | late-drive_take1 | no | song_alone | 17 | 3 | 0.062 to 0.410 | 68 | 4 |
| heldout | late-drive_take1 | no | traffic+song | 115 | 16 | 0.087 to 0.214 | 460 | 34 |
| heldout | late-drive_take2 | no | song_alone | 19 | 5 | 0.118 to 0.488 | 76 | 6 |
| heldout | late-drive_take2 | no | traffic+song | 80 | 10 | 0.069 to 0.215 | 320 | 11 |
| val | alarm-drop_take2 | yes | song_alone | 64 | 7 | 0.054 to 0.209 | 256 | 13 |
| val | windows-down_take2 | no | song_alone | 8 | 3 | 0.137 to 0.694 | 32 | 5 |

## float vs int8
- window decisions equal: 10157 of 10520
- item decisions equal: 2519 of 2630
- siren-minus-not margin, float vs dequantised int8: mean abs error 0.4939, max 2.1384, correlation 0.99914
