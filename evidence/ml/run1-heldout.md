# Held-out results

Run `main`, epoch 38, 2630 held-out items. Offline, Python, these clips only.
Item rule: siren if any of 4 windows is positive. Audio column: real = sireNNet clips only; own song = our generated songs (ml/DATA-CARD.md section 3), split by song; SYNTHETIC = synthetic music placeholder, not evidence about real music.

## int8 model (as exported), item level
| kind | ratio dB | n | hits | misses | false alarms | rate | Wilson 95% | audio |
|---|---|---|---|---|---|---|---|---|
| siren_alone | - | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | real |
| siren+traffic | 10 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | real |
| siren+traffic | 0 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | real |
| siren+traffic | -6 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | real |
| siren+traffic | -12 | 87 | 77 | 10 | - | 0.885 | 0.801 to 0.936 | real |
| siren+traffic | -18 | 87 | 61 | 26 | - | 0.701 | 0.598 to 0.787 | real |
| siren+song | 10 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | own song |
| siren+song | 0 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | own song |
| siren+song | -6 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | own song |
| siren+song | -12 | 87 | 84 | 3 | - | 0.966 | 0.903 to 0.988 | own song |
| siren+song | -18 | 87 | 77 | 10 | - | 0.885 | 0.801 to 0.936 | own song |
| siren+siren_song | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+siren_song | 0 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+siren_song | -6 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | own song |
| siren+siren_song | -12 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | own song |
| siren+siren_song | -18 | 87 | 81 | 6 | - | 0.931 | 0.858 to 0.968 | own song |
| siren+synth_music | 10 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | SYNTHETIC |
| siren+synth_music | 0 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | SYNTHETIC |
| siren+synth_music | -6 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | SYNTHETIC |
| siren+synth_music | -12 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | SYNTHETIC |
| siren+synth_music | -18 | 87 | 76 | 11 | - | 0.874 | 0.788 to 0.928 | SYNTHETIC |
| traffic_alone | - | 63 | - | - | 30 | 0.476 | 0.358 to 0.597 | real |
| song_alone | - | 65 | - | - | 41 | 0.631 | 0.509 to 0.738 | own song |
| traffic+song | 10 | 63 | - | - | 23 | 0.365 | 0.257 to 0.489 | own song |
| traffic+song | 0 | 63 | - | - | 26 | 0.413 | 0.300 to 0.536 | own song |
| traffic+song | -6 | 63 | - | - | 29 | 0.460 | 0.343 to 0.582 | own song |
| traffic+song | -12 | 63 | - | - | 31 | 0.492 | 0.373 to 0.612 | own song |
| traffic+song | -18 | 63 | - | - | 32 | 0.508 | 0.388 to 0.627 | own song |
| traffic+synth_music | 10 | 63 | - | - | 30 | 0.476 | 0.358 to 0.597 | SYNTHETIC |
| traffic+synth_music | 0 | 63 | - | - | 31 | 0.492 | 0.373 to 0.612 | SYNTHETIC |
| traffic+synth_music | -6 | 63 | - | - | 26 | 0.413 | 0.300 to 0.536 | SYNTHETIC |
| traffic+synth_music | -12 | 63 | - | - | 33 | 0.524 | 0.403 to 0.642 | SYNTHETIC |
| traffic+synth_music | -18 | 63 | - | - | 48 | 0.762 | 0.644 to 0.850 | SYNTHETIC |
| synth_music_alone | - | 45 | - | - | 5 | 0.111 | 0.048 to 0.235 | SYNTHETIC |

## float model, item level
| kind | ratio dB | n | hits | misses | false alarms | rate | Wilson 95% | audio |
|---|---|---|---|---|---|---|---|---|
| siren_alone | - | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | real |
| siren+traffic | 10 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | real |
| siren+traffic | 0 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | real |
| siren+traffic | -6 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | real |
| siren+traffic | -12 | 87 | 79 | 8 | - | 0.908 | 0.829 to 0.953 | real |
| siren+traffic | -18 | 87 | 64 | 23 | - | 0.736 | 0.634 to 0.817 | real |
| siren+song | 10 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | own song |
| siren+song | 0 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | own song |
| siren+song | -6 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | own song |
| siren+song | -12 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+song | -18 | 87 | 80 | 7 | - | 0.920 | 0.843 to 0.960 | own song |
| siren+siren_song | 10 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+siren_song | 0 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | own song |
| siren+siren_song | -6 | 87 | 85 | 2 | - | 0.977 | 0.920 to 0.994 | own song |
| siren+siren_song | -12 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | own song |
| siren+siren_song | -18 | 87 | 81 | 6 | - | 0.931 | 0.858 to 0.968 | own song |
| siren+synth_music | 10 | 87 | 87 | 0 | - | 1.000 | 0.958 to 1.000 | SYNTHETIC |
| siren+synth_music | 0 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | SYNTHETIC |
| siren+synth_music | -6 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | SYNTHETIC |
| siren+synth_music | -12 | 87 | 86 | 1 | - | 0.989 | 0.938 to 0.998 | SYNTHETIC |
| siren+synth_music | -18 | 87 | 79 | 8 | - | 0.908 | 0.829 to 0.953 | SYNTHETIC |
| traffic_alone | - | 63 | - | - | 33 | 0.524 | 0.403 to 0.642 | real |
| song_alone | - | 65 | - | - | 41 | 0.631 | 0.509 to 0.738 | own song |
| traffic+song | 10 | 63 | - | - | 27 | 0.429 | 0.314 to 0.551 | own song |
| traffic+song | 0 | 63 | - | - | 28 | 0.444 | 0.328 to 0.567 | own song |
| traffic+song | -6 | 63 | - | - | 29 | 0.460 | 0.343 to 0.582 | own song |
| traffic+song | -12 | 63 | - | - | 31 | 0.492 | 0.373 to 0.612 | own song |
| traffic+song | -18 | 63 | - | - | 36 | 0.571 | 0.449 to 0.686 | own song |
| traffic+synth_music | 10 | 63 | - | - | 34 | 0.540 | 0.418 to 0.657 | SYNTHETIC |
| traffic+synth_music | 0 | 63 | - | - | 31 | 0.492 | 0.373 to 0.612 | SYNTHETIC |
| traffic+synth_music | -6 | 63 | - | - | 30 | 0.476 | 0.358 to 0.597 | SYNTHETIC |
| traffic+synth_music | -12 | 63 | - | - | 37 | 0.587 | 0.464 to 0.700 | SYNTHETIC |
| traffic+synth_music | -18 | 63 | - | - | 50 | 0.794 | 0.678 to 0.875 | SYNTHETIC |
| synth_music_alone | - | 45 | - | - | 5 | 0.111 | 0.048 to 0.235 | SYNTHETIC |

## int8 model, window level
| kind | ratio dB | n | hits | misses | false alarms | rate | Wilson 95% | audio |
|---|---|---|---|---|---|---|---|---|
| siren_alone | - | 348 | 340 | 8 | - | 0.977 | 0.955 to 0.988 | real |
| siren+traffic | 10 | 348 | 340 | 8 | - | 0.977 | 0.955 to 0.988 | real |
| siren+traffic | 0 | 348 | 333 | 15 | - | 0.957 | 0.930 to 0.974 | real |
| siren+traffic | -6 | 348 | 304 | 44 | - | 0.874 | 0.835 to 0.904 | real |
| siren+traffic | -12 | 348 | 229 | 119 | - | 0.658 | 0.607 to 0.706 | real |
| siren+traffic | -18 | 348 | 125 | 223 | - | 0.359 | 0.311 to 0.411 | real |
| siren+song | 10 | 348 | 340 | 8 | - | 0.977 | 0.955 to 0.988 | own song |
| siren+song | 0 | 348 | 335 | 13 | - | 0.963 | 0.937 to 0.978 | own song |
| siren+song | -6 | 348 | 326 | 22 | - | 0.937 | 0.906 to 0.958 | own song |
| siren+song | -12 | 348 | 288 | 60 | - | 0.828 | 0.784 to 0.864 | own song |
| siren+song | -18 | 348 | 237 | 111 | - | 0.681 | 0.630 to 0.728 | own song |
| siren+siren_song | 10 | 348 | 336 | 12 | - | 0.966 | 0.941 to 0.980 | own song |
| siren+siren_song | 0 | 348 | 333 | 15 | - | 0.957 | 0.930 to 0.974 | own song |
| siren+siren_song | -6 | 348 | 316 | 32 | - | 0.908 | 0.873 to 0.934 | own song |
| siren+siren_song | -12 | 348 | 287 | 61 | - | 0.825 | 0.781 to 0.861 | own song |
| siren+siren_song | -18 | 348 | 223 | 125 | - | 0.641 | 0.589 to 0.689 | own song |
| siren+synth_music | 10 | 348 | 339 | 9 | - | 0.974 | 0.952 to 0.986 | SYNTHETIC |
| siren+synth_music | 0 | 348 | 334 | 14 | - | 0.960 | 0.934 to 0.976 | SYNTHETIC |
| siren+synth_music | -6 | 348 | 330 | 18 | - | 0.948 | 0.920 to 0.967 | SYNTHETIC |
| siren+synth_music | -12 | 348 | 295 | 53 | - | 0.848 | 0.806 to 0.882 | SYNTHETIC |
| siren+synth_music | -18 | 348 | 225 | 123 | - | 0.647 | 0.595 to 0.695 | SYNTHETIC |
| traffic_alone | - | 252 | - | - | 56 | 0.222 | 0.175 to 0.278 | real |
| song_alone | - | 260 | - | - | 93 | 0.358 | 0.302 to 0.418 | own song |
| traffic+song | 10 | 252 | - | - | 51 | 0.202 | 0.157 to 0.256 | own song |
| traffic+song | 0 | 252 | - | - | 55 | 0.218 | 0.172 to 0.273 | own song |
| traffic+song | -6 | 252 | - | - | 64 | 0.254 | 0.204 to 0.311 | own song |
| traffic+song | -12 | 252 | - | - | 76 | 0.302 | 0.248 to 0.361 | own song |
| traffic+song | -18 | 252 | - | - | 80 | 0.317 | 0.263 to 0.377 | own song |
| traffic+synth_music | 10 | 252 | - | - | 59 | 0.234 | 0.186 to 0.290 | SYNTHETIC |
| traffic+synth_music | 0 | 252 | - | - | 71 | 0.282 | 0.230 to 0.340 | SYNTHETIC |
| traffic+synth_music | -6 | 252 | - | - | 54 | 0.214 | 0.168 to 0.269 | SYNTHETIC |
| traffic+synth_music | -12 | 252 | - | - | 73 | 0.290 | 0.237 to 0.349 | SYNTHETIC |
| traffic+synth_music | -18 | 252 | - | - | 121 | 0.480 | 0.419 to 0.542 | SYNTHETIC |
| synth_music_alone | - | 180 | - | - | 11 | 0.061 | 0.034 to 0.106 | SYNTHETIC |

## int8 false alarms per song take (no siren added)
Held-out takes are pinned in ml/heldout-music.sha256. Val takes are NOT held-out evidence: val picked the epoch and each val song also has a take in training.
| split | take | siren sound in song | kind | items | item false alarms | Wilson 95% | windows | window false alarms |
|---|---|---|---|---|---|---|---|---|
| heldout | city-lights-siren_take1 | yes | song_alone | 15 | 10 | 0.417 to 0.848 | 60 | 22 |
| heldout | city-lights-siren_take1 | yes | traffic+song | 80 | 33 | 0.311 to 0.522 | 320 | 80 |
| heldout | city-lights-siren_take2 | yes | song_alone | 14 | 13 | 0.685 to 0.987 | 56 | 35 |
| heldout | city-lights-siren_take2 | yes | traffic+song | 40 | 32 | 0.652 to 0.895 | 160 | 80 |
| heldout | late-drive_take1 | no | song_alone | 17 | 8 | 0.262 to 0.690 | 68 | 18 |
| heldout | late-drive_take1 | no | traffic+song | 115 | 45 | 0.307 to 0.483 | 460 | 90 |
| heldout | late-drive_take2 | no | song_alone | 19 | 10 | 0.317 to 0.727 | 76 | 18 |
| heldout | late-drive_take2 | no | traffic+song | 80 | 31 | 0.288 to 0.497 | 320 | 76 |
| val | alarm-drop_take2 | yes | song_alone | 64 | 25 | 0.281 to 0.513 | 256 | 48 |
| val | windows-down_take2 | no | song_alone | 8 | 8 | 0.676 to 1.000 | 32 | 25 |

## float vs int8
- window decisions equal: 10277 of 10520
- item decisions equal: 2584 of 2630
- siren-minus-not margin, float vs dequantised int8: mean abs error 0.2428, max 1.0969, correlation 0.99945
