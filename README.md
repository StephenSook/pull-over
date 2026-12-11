# Pull Over

Deaf and hard-of-hearing drivers see when an ambulance is coming, even with the music loud or the car stereo crashed.

Prototype, not for real-world use. It has never been fitted to a vehicle. It is advisory, not a safety system: it adds a visual and haptic warning and never replaces the driver's own attention to the road.

What runs today, each with a log in `evidence/target/`: the warning path (`mic`, `listener`, `pullover`), the AI check (`classifier`), the stereo (`tunes`) and the state stream for the dash and phones (`bridge`) run as separate processes on QNX 8.0, in a QNX guest under QEMU on a Mac. All seven, with the Rust audio gate (`pogate`), start by themselves from our own boot image, under their own SLM instance, and `pullctl doctor` checks them after a cold boot (`evidence/boot/cold-boot-stack.log`); the image is the QNX quickstart image plus our files, built by `tools/build_ifs_po.py`. From a cold boot, the stereo can be killed and the warning still comes up (`evidence/target/wow-green.log`, with the dash stream as received in `evidence/target/wow-stream.jsonl`). Sound reaches the guest as recorded clips played inside it, or over io-sock through the gate, labelled REPLAY or MIXED. We have not installed QNX's sound packages (they need a myQNX login; `docs/spikes/S1.md`), so QNX's own sound stack is not used. `docs/QNX-MAP.md` lists each QNX feature with its status and log.

Work in progress for the QNX Global Hackathon (December 2026). See `docs/PREREG.md` for the pass rules written before any counted run.

The website and the in-car dash screen are in `web/`. See `web/README.md` to run them and `web/DESIGN.md` for the shared design system.

Licence: Apache-2.0. QNX is a trademark of BlackBerry Limited.
