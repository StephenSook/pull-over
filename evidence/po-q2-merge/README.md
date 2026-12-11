# Lane PO-Q2 evidence after merging main

Prototype, not for real-world use. The same green tests as `evidence/po-q2/` (see its README for
what each checks and for the red runs), run again on commit 99f0ae0: this branch merged with
main after main took the PO-ML lane's listener and detector changes. The boot image is
`boot-image.log` (SHA-256 26f700ab...). Same guest (po-b), same rules: counts, states and levels
of our own software only, no QNX timings. The red runs were not repeated: each shows a build
without the change (git main, a mutant, or no policy), which the merge does not alter.
