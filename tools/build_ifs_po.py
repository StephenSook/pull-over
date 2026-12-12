#!/usr/bin/env python3
"""Build Pull Over's boot image (ifs-po.bin) from the QEMU quickstart image, plus our files.

    python3 -I tools/build_ifs_po.py --out <guest dir>/ifs-po.bin [--gate-port N]

The recipe, so the image can be rebuilt (nothing from QNX is in this repo; licence 4.6(g)):

 1. In the build container (qnx-dev), extract every file of the quickstart IFS
    ($HOME/qnx800/images/qemu/qemu/output/ifs.bin) with dumpifs.
 2. Rewrite the quickstart's own buildfile (output/build/ifs.build) so every file comes from
    that extraction. The boot block keeps its startup and kernel lines, but both binaries
    come from the installed SDP ($QNX_TARGET/x86_64/boot/sys): mkifs links them for the
    image, and the quickstart's copies are already linked ("Can not find required linker").
    So the kernel is the SDP's build, not the quickstart's. "+optional" is dropped, so a
    file that cannot be found stops the build instead of going missing.
 3. Add config/ifs/slm-po.xml to the system SLM config: it starts our own SLM instance
    (/dev/slm-po) on /proc/boot/pullover.xml. It does not wait for the root file system:
    everything the alert stack loads is in the boot image.
 4. Add our files (config/ifs/po-files.txt) and the SDP files we need
    (config/ifs/po-sdp-files.txt: libc++ for the alert stack, the media disk driver,
    secpolpush) to /proc/boot. Compile our security policy (config/secpol/pullover.policy)
    with the SDP's secpolcompile into /proc/boot/secpol.bin, the one place secpolpush and the
    rest of the system look for it (it is pushed after boot, not at boot; slm-po.xml says why).
    Run mkifs.
 5. Extract our image too and compare it with the quickstart's, entry by entry: every
    quickstart file and link must still be there with the same content. ELF program headers
    are compared with p_paddr zeroed, because mkifs writes each file's place in the image
    there. Only slm.cfg and the kernel may differ; the added entries must be exactly ours.

--gate-port N points the image's audio gate at Mac port N instead of 7071 (the image's copy
of pullover.xml only), so a second guest on the same Mac never takes another guest's sender.

--sound adds QNX's sound stack for the virtio sound card (lane PO-SND, docs/lanes/po-snd.md):
the SDP's io-snd, libasound, the software mixer, aplay and arecord
(config/ifs/po-snd-sdp-files.txt), the virtio sound driver that tools/build_vsnd.py builds
with its LICENSE and NOTICE, our io-snd config and SLM wrapper (config/ifs/po-snd-files.txt),
a /proc/boot/libpci.so link (io-snd loads that name), and the po-io-snd component
(config/snd/io-snd-slm.xml) in the image's pullover.xml, before po-mic. It also gives po-media
PCI_CAP_MODULE_DIR=/proc/boot, so the media disk's driver uses MSI instead of sharing IRQ 10
with the sound card (media_msi()). Boot such an image with -device virtio-sound-pci
(tools/qemu/run-po.sh QEMU_EXTRA).

The output path must not be the shared stock image (qnx-env/qemu-run/ifs.bin): another
guest boots from it. Exit 0 when the image was built and the comparison passed.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import uuid
import xml.parsers.expat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTAINER = "qnx-dev"
# Each build gets its own folder in the container, so two builds at once never mix files.
WORK = f"/tmp/po-ifs-{uuid.uuid4().hex[:8]}"
GATE_CONNECT = "--connect 10.0.2.2:7071"
QUICKSTART = "$HOME/qnx800/images/qemu/qemu/output"
# Entries whose content may legitimately differ from the quickstart's.
MAY_DIFFER = {"proc/boot/slm.cfg", "proc/boot/procnto-smp-instr"}

# Runs inside the container (python3 there). argv: work dir, quickstart output dir.
INNER = r'''
import os, re, subprocess, sys
work, qs = sys.argv[1], sys.argv[2]
secpol_boot = "secpol-boot" in sys.argv[3:]
sound = "sound" in sys.argv[3:]
x = f"{work}/x"
src = open(f"{qs}/build/ifs.build").read().splitlines()
target = os.environ["QNX_TARGET"]

def extracted(name):
    p = f"{x}/proc/boot/{name}"
    if not os.path.isfile(p):
        sys.exit(f"build_ifs_po: {name} is not in the quickstart image")
    return p

sysmap = {}
if secpol_boot:
    for row in open(f"{work}/po/slm-types.txt"):
        f = row.split("#", 1)[0].split()
        if f and f[0] == "system":
            if len(f) != 3 or f[1] in sysmap:
                sys.exit(f"build_ifs_po: bad or repeated system row in slm-types.txt: {row.strip()}")
            sysmap[f[1]] = f[2]
    if "*" not in sysmap:
        sys.exit("build_ifs_po: slm-types.txt has no 'system * <type>' row")
    # The quickstart's login sessions must be named, in login_t: a session left to "system *"
    # would run in "default", whose attach rules give a user that is not root the pathspace
    # ability (config/secpol/pullover.policy).
    for c in ("console", "ssh", "qconn"):
        if sysmap.get(c) != "login_t":
            sys.exit(f"build_ifs_po: slm-types.txt must start the login session {c} in login_t")

out, depth, files, pushes = [], 0, 0, 0
in_script = False  # inside the boot script block, "[+script] startup-script = {"
attr = re.compile(r"^((?:\[[^\]]*\]\s*)*)(.*)$")
for line in src:
    s = line.strip()
    if depth:
        if secpol_boot and in_script and re.match(r"slm\s.*\s/proc/boot/slm\.cfg\b", s):
            # The policy in force before the system's SLM starts anything (as mkqnximage --secpol
            # does), so every component it starts runs under it from the first.
            out.append('    display_msg "---> Loading the Pull Over security policy"')
            out.append("    secpolpush")
            pushes += 1
            # The system's SLM itself registers /dev/slm-init: it starts in the system's type
            # ("system *" in slm-types.txt; "on" is in the image), named rather than left to
            # inheritance.
            out.append(line[: len(line) - len(line.lstrip())] + f"on -T {sysmap['*']} " + s)
            continue
        out.append(line)
        if s == "}":
            depth -= 1
            in_script = False
        continue
    if s.startswith("[search="):
        out.append(f"[search={target}/x86_64/boot/sys:{target}/x86_64]")
        continue
    if s == "[+optional]" or not s or s.startswith("#"):
        if s != "[+optional]":
            out.append(line)
        continue
    attrs, rest = attr.match(s).groups()
    if rest.endswith("{"):
        out.append(line)
        depth += 1
        in_script = "+script" in attrs and rest.split("=")[0].strip() == "startup-script"
        continue
    if "type=link" in attrs or not rest:
        out.append(line)
        continue
    name, _, host = rest.partition("=")
    name, host = name.strip(), host.strip()
    if not host:
        name, host = os.path.basename(name), name
    if name == "slm.cfg":
        out.append(f"{attrs}slm.cfg={work}/slm.cfg")
    else:
        out.append(f"{attrs}{name}={extracted(name)}")
    files += 1

slm = open(f"{x}/proc/boot/slm.cfg").read()
snippet = open(f"{work}/po/slm-po.xml").read()
if slm.count("</SLM:system>") != 1:
    sys.exit("build_ifs_po: the quickstart slm.cfg does not end its system once")
slm = slm.replace("</SLM:system>", snippet + "</SLM:system>")
if secpol_boot:
    if pushes != 1:
        sys.exit(f"build_ifs_po: found the system SLM start {pushes} times in the boot script, want 1")
    # With a policy in force, SLM starts no component that has no type. The system's own
    # components (and our po-slm) get theirs from the "system" rows of config/secpol/slm-types.txt.
    comps = len(re.findall(r"<SLM:component\b", slm))
    names = re.findall(r'<SLM:component name="([^"]+)"[^>]*>', slm)
    if len(names) != comps or len(set(names)) != comps:
        sys.exit(f"build_ifs_po: {comps} system SLM components, {len(names)} with a plain name")
    unknown = sorted(set(sysmap) - set(names) - {"*"})
    if unknown:
        sys.exit(f"build_ifs_po: slm-types.txt names system components that do not exist: {unknown}")
    slm, n = re.subn(r'(<SLM:component name="([^"]+)"[^>]*>)',
                     lambda m: m.group(1) + f"\n    <SLM:type>{sysmap.get(m.group(2), sysmap['*'])}</SLM:type>", slm)
    if n != comps or slm.count("<SLM:type>") != comps:
        sys.exit(f"build_ifs_po: typed {n} of {comps} system SLM components")
    print(f"secpol-boot: policy pushed in the boot script; {n} system SLM components typed: " +
          ", ".join(f"{k}={v}" for k, v in sorted(sysmap.items())))
open(f"{work}/slm.cfg", "w").write(slm)

out += ["", "#############################################", "### Pull Over (tools/build_ifs_po.py)",
        "#############################################"]
for row in open(f"{work}/po/po-files.txt"):
    row = row.strip()
    if not row or row.startswith("#"):
        continue
    name, host, perms = row.split()
    out.append(f"[uid=0 gid=0 perms={perms}] {name}={work}/po/{os.path.basename(host)}")
    files += 1
out += ["", "### From the installed SDP (config/ifs/po-sdp-files.txt)"]
for row in open(f"{work}/po/po-sdp-files.txt"):
    row = row.strip()
    if not row or row.startswith("#"):
        continue
    name, path, perms = row.split()
    full = f"{target}/x86_64/{path}"
    if not os.path.isfile(full):
        sys.exit(f"build_ifs_po: {full} is not in the SDP")
    out.append(f"[uid=0 gid=0 perms={perms}] {name}={full}")
    files += 1
if sound:
    out += ["", "### Sound (--sound): config/ifs/po-snd-files.txt"]
    for row in open(f"{work}/po/po-snd-files.txt"):
        row = row.strip()
        if not row or row.startswith("#"):
            continue
        name, host, perms = row.split()
        out.append(f"[uid=0 gid=0 perms={perms}] {name}={work}/po/{os.path.basename(host)}")
        files += 1
    out += ["", "### Sound (--sound) from the installed SDP: config/ifs/po-snd-sdp-files.txt"]
    for row in open(f"{work}/po/po-snd-sdp-files.txt"):
        row = row.strip()
        if not row or row.startswith("#"):
            continue
        name, path, perms = row.split()
        full = f"{target}/x86_64/{path}"
        if not os.path.isfile(full):
            sys.exit(f"build_ifs_po: {full} is not in the SDP (install sound.io_snd and sound.alsa)")
        out.append(f"[uid=0 gid=0 perms={perms}] {name}={full}")
        files += 1
    # io-snd loads the driver's PCI library by the unversioned name.
    out.append("[type=link] libpci.so=libpci.so.3.0")
out += ["", "### Our security policy, compiled from config/secpol/pullover.policy",
        f"[uid=0 gid=0 perms=0444] secpol.bin={work}/po/secpol.bin"]
files += 1
if secpol_boot:
    # A marker the on-target tests read (tests/target/lib.sh): this image pushes the policy at
    # boot, so a test's own SLM copy must give its components types too.
    open(f"{work}/po/secpol-boot", "w").write("our security policy is pushed by the boot script\n")
    out.append(f"[uid=0 gid=0 perms=0444] secpol-boot={work}/po/secpol-boot")
    files += 1
open(f"{work}/ifs-po.build", "w").write("\n".join(out) + "\n")
print(f"buildfile lines={len(out)} files={files}")
'''


def sh(cmd: str, stdin: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess:
    full = f"source ~/qnx800/qnxsdp-env.sh >/dev/null && {cmd}"
    r = subprocess.run(["docker", "exec", "-i", CONTAINER, "bash", "-c", full], input=stdin, capture_output=True)
    if check and r.returncode != 0:
        sys.stderr.write(r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace"))
        raise SystemExit(f"build_ifs_po: failed: {cmd}")
    return r


# Runs inside the container. argv: old extraction, new extraction. Prints one JSON object.
COMPARE = r'''
import json, os, struct, sys
old, new = sys.argv[1], sys.argv[2]

def entries(root):
    out = {}
    for d, dirs, files in os.walk(root):
        for n in dirs + files:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, root)
            if os.path.islink(p):
                out[rel] = "link:" + os.readlink(p)
            elif os.path.isfile(p):
                out[rel] = p
    return out

def body(path):
    b = bytearray(open(path, "rb").read())
    if b[:4] == b"\x7fELF" and b[4] == 2:
        phoff, = struct.unpack_from("<Q", b, 32)
        phentsize, phnum = struct.unpack_from("<HH", b, 54)
        for k in range(phnum):
            struct.pack_into("<Q", b, phoff + k * phentsize + 24, 0)
    return bytes(b)

a, b = entries(old), entries(new)
same = lambda n: (a[n] == b[n]) if a[n].startswith("link:") or b[n].startswith("link:") else body(a[n]) == body(b[n])
print(json.dumps({
    "old": len(a), "old_files": sum(not v.startswith("link:") for v in a.values()),
    "missing": sorted(set(a) - set(b)), "added": sorted(set(b) - set(a)),
    "changed": sorted(n for n in set(a) & set(b) if not same(n)),
}))
'''


INNER_ARGS: list[str] = []
SLM_TYPES = ROOT / "config" / "secpol" / "slm-types.txt"


def system_type() -> str:
    """The type of the system's SLM components not named (the "system * <type>" row)."""
    rows = [r.split("#", 1)[0].split() for r in SLM_TYPES.read_text().splitlines()]
    found = [r[2] for r in rows if len(r) == 3 and r[:2] == ["system", "*"]]
    if len(found) != 1:
        raise SystemExit("build_ifs_po: slm-types.txt needs exactly one 'system * <type>' row")
    return found[0]


def slm_types(xml_text: str) -> str:
    """Our SLM config with a type for every component, from config/secpol/slm-types.txt, which
    must name each component exactly once (no default by omission: a missing row must not
    quietly start the stereo in a broad type). With a policy in force, SLM starts no component
    that has no type."""
    mapping: dict[str, str] = {}
    for row in SLM_TYPES.read_text().splitlines():
        row = row.split("#", 1)[0].strip()
        if not row or row.split()[0] == "system":
            continue
        parts = row.split()
        if len(parts) != 2 or parts[0] in mapping:
            raise SystemExit(f"build_ifs_po: bad or repeated row in {SLM_TYPES.name}: {row!r}")
        mapping[parts[0]] = parts[1]
    if len(re.findall(r"<SLM:component\b", xml_text)) != len(re.findall(r'<SLM:component name="[^"]+">', xml_text)):
        raise SystemExit("build_ifs_po: a component in config/slm/pullover.xml is not in the form <SLM:component name=\"...\">")
    names = re.findall(r'<SLM:component name="([^"]+)">', xml_text)
    if sorted(set(names)) != sorted(mapping) or len(names) != len(set(names)):
        raise SystemExit(f"build_ifs_po: {SLM_TYPES.name} must name each component once: "
                         f"missing {sorted(set(names) - set(mapping))}, extra {sorted(set(mapping) - set(names))}")
    if "<SLM:type>" in xml_text:
        raise SystemExit("build_ifs_po: config/slm/pullover.xml already has types; they come from slm-types.txt")
    out = re.sub(r'(<SLM:component name="([^"]+)">)',
                 lambda m: f"{m.group(1)}\n    <SLM:type>{mapping[m.group(2)]}</SLM:type>", xml_text)
    print("secpol-boot: our SLM components typed " + ", ".join(f"{n}={mapping[n]}" for n in names))
    return out


IO_SND_SLM = ROOT / "config" / "snd" / "io-snd-slm.xml"
MIC_COMPONENT = '<SLM:component name="po-mic">'


def add_io_snd(xml_text: str) -> str:
    """Our SLM config with the po-io-snd component (config/snd/io-snd-slm.xml) inserted before
    po-mic and its one-line comment."""
    lines = xml_text.split("\n")
    at = [i for i, line in enumerate(lines) if line.strip() == MIC_COMPONENT]
    if len(at) != 1 or not lines[at[0] - 1].strip().startswith("<!--") or not lines[at[0] - 1].strip().endswith("-->"):
        raise SystemExit(f"build_ifs_po: config/slm/pullover.xml needs {MIC_COMPONENT} once, after a one-line comment")
    snippet = IO_SND_SLM.read_text().rstrip("\n").split("\n") + [""]
    out = "\n".join(lines[:at[0] - 1] + snippet + lines[at[0] - 1:])
    out = media_msi(out)
    xml.parsers.expat.ParserCreate().Parse(out, True)
    print("sound: po-io-snd added to the image's pullover.xml, before po-mic")
    return out


MEDIA_COMPONENT = '<SLM:component name="po-media">'
MEDIA_MSI = "    <SLM:envvar>PCI_CAP_MODULE_DIR=/proc/boot</SLM:envvar>"


def media_msi(xml_text: str) -> str:
    """Our SLM config with PCI_CAP_MODULE_DIR=/proc/boot in po-media's environment, so the media
    disk's driver (devb-ahci) can load the PCI server's MSI module from the boot image and use
    MSI. Without it devb-ahci uses the AHCI controller's shared line interrupt, IRQ 10, and the
    virtio sound driver is on IRQ 10 too (its library takes the line interrupt even when MSI-X
    is there); the guest programs IRQ 10 edge-triggered, and a sound interrupt and a disk
    interrupt that overlap can leave the line high with no new edge, after which every media
    read times out (seen 2026-12-11: eide_timer timeouts, /media reads hung). Sound images
    only: without the sound card nothing shares the line."""
    lines = xml_text.split("\n")
    at = [i for i, line in enumerate(lines) if line.strip() == MEDIA_COMPONENT]
    if len(at) != 1 or "<SLM:command>/proc/boot/devb-ahci</SLM:command>" not in lines[at[0] + 1]:
        raise SystemExit(f"build_ifs_po: config/slm/pullover.xml needs {MEDIA_COMPONENT} once, "
                         "with devb-ahci as its command on the next line")
    out = "\n".join(lines[:at[0] + 2] + [MEDIA_MSI] + lines[at[0] + 2:])
    print("sound: po-media's devb-ahci gets PCI_CAP_MODULE_DIR=/proc/boot (MSI, off the sound card's IRQ)")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path, help="where to write ifs-po.bin")
    ap.add_argument("--gate-port", type=int, default=7071, help="Mac port the image's gate dials")
    ap.add_argument("--secpol-boot", action="store_true",
                    help="push our security policy in the boot script, before SLM starts anything, and "
                         "give every SLM component a type (config/secpol/slm-types.txt)")
    ap.add_argument("--sound", action="store_true",
                    help="add QNX io-snd with the virtio sound driver and start it under our SLM (lane PO-SND)")
    args = ap.parse_args()
    if args.sound and args.secpol_boot:
        raise SystemExit("build_ifs_po: --sound with --secpol-boot is not supported yet: our policy and "
                         "config/secpol/slm-types.txt have no type or rules for io-snd")
    if not 1 <= args.gate_port <= 65535:
        raise SystemExit(f"build_ifs_po: --gate-port {args.gate_port} is not a TCP port (1 to 65535)")
    out = args.out.resolve()
    if out.name == "ifs.bin" or (out.parent.name == "qemu-run"):
        raise SystemExit("build_ifs_po: refusing to write the shared stock image or its folder")

    # SLM refuses a config that is not well-formed XML at boot ("--" inside a comment did it
    # once), and then nothing of ours starts: check both files here instead.
    for cfg, wrap in (("config/slm/pullover.xml", False), ("config/ifs/slm-po.xml", True)):
        body = (ROOT / cfg).read_text()
        try:
            xml.parsers.expat.ParserCreate().Parse(f"<x>{body}</x>" if wrap else body, True)
        except xml.parsers.expat.ExpatError as e:
            raise SystemExit(f"build_ifs_po: {cfg} is not well-formed XML: {e}")

    def rows_of(name: str) -> list[list[str]]:
        return [r.split() for r in (ROOT / "config" / "ifs" / name).read_text().splitlines()
                if r.strip() and not r.startswith("#")]

    rows = rows_of("po-files.txt")
    sdp_rows = rows_of("po-sdp-files.txt")
    snd_rows = rows_of("po-snd-files.txt") if args.sound else []
    snd_sdp_rows = rows_of("po-snd-sdp-files.txt") if args.sound else []
    for _name, host, _perms in snd_rows:
        if not (ROOT / host).is_file():
            raise SystemExit(f"build_ifs_po: {host} is missing (run tools/build_vsnd.py first)")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for _name, host, _perms in rows:
            if host == "config/slm/pullover.xml" and (args.gate_port != 7071 or args.secpol_boot or args.sound):
                cfg_text = (ROOT / host).read_text()
                if args.gate_port != 7071:
                    if cfg_text.count(GATE_CONNECT) != 1:
                        raise SystemExit(f"build_ifs_po: {host} does not name {GATE_CONNECT} exactly once")
                    cfg_text = cfg_text.replace(GATE_CONNECT, f"--connect 10.0.2.2:{args.gate_port}")
                    print(f"gate: this image's gate dials Mac port {args.gate_port}")
                if args.secpol_boot:
                    cfg_text = slm_types(cfg_text)
                if args.sound:
                    cfg_text = add_io_snd(cfg_text)
                data = cfg_text.encode()
                info = tarfile.TarInfo(f"po/{Path(host).name}")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
                continue
            tar.add(ROOT / host, arcname=f"po/{Path(host).name}")
        for extra in ("slm-po.xml", "po-files.txt", "po-sdp-files.txt"):
            tar.add(ROOT / "config" / "ifs" / extra, arcname=f"po/{extra}")
        for _name, host, _perms in snd_rows:
            tar.add(ROOT / host, arcname=f"po/{Path(host).name}")
        if args.sound:
            for extra in ("po-snd-files.txt", "po-snd-sdp-files.txt"):
                tar.add(ROOT / "config" / "ifs" / extra, arcname=f"po/{extra}")
        tar.add(SLM_TYPES, arcname="po/slm-types.txt")
        tar.add(ROOT / "config" / "secpol" / "pullover.policy", arcname="po/pullover.policy")
    sh(f"mkdir -p {WORK}/x && tar -xf - -C {WORK}", stdin=buf.getvalue())
    sh(f"secpolcompile -o {WORK}/po/secpol.bin {WORK}/po/pullover.policy")
    if args.secpol_boot:
        INNER_ARGS.append("secpol-boot")
    if args.sound:
        INNER_ARGS.append("sound")
    sh(f"dumpifs -x -d {WORK}/x {QUICKSTART}/ifs.bin >/dev/null 2>&1; test -f {WORK}/x/proc/boot/slm.cfg")
    r = sh(f"python3 -I - {WORK} {QUICKSTART} {' '.join(INNER_ARGS)}", stdin=INNER.encode())
    print(r.stdout.decode().strip())
    r = sh(f"cd {WORK} && mkifs ifs-po.build ifs-po.bin > mkifs.log 2>&1", check=False)
    if r.returncode != 0:
        print(sh(f"tail -5 {WORK}/mkifs.log", check=False).stdout.decode().strip())
        raise SystemExit(f"build_ifs_po: mkifs failed rc={r.returncode}")

    sh(f"rm -rf {WORK}/y && mkdir {WORK}/y && (dumpifs -x -d {WORK}/y {WORK}/ifs-po.bin >/dev/null 2>&1; true)")
    cmp = json.loads(sh(f"python3 -I - {WORK}/x {WORK}/y", stdin=COMPARE.encode()).stdout)
    ours = {f"proc/boot/{r[0]}" for r in rows + sdp_rows + snd_rows + snd_sdp_rows} | {"proc/boot/secpol.bin"}
    if args.sound:
        ours.add("proc/boot/libpci.so")
    if args.secpol_boot:
        ours.add("proc/boot/secpol-boot")
    # With --secpol-boot the boot script also differs: it pushes the policy before SLM starts.
    may_differ = MAY_DIFFER | ({"proc/boot/startup-script"} if args.secpol_boot else set())
    changed = [n for n in cmp["changed"] if n not in may_differ]
    print(f"compare: quickstart entries={cmp['old']} files={cmp['old_files']} added={cmp['added']}")
    print(f"compare: changed (allowed)={[n for n in cmp['changed'] if n in may_differ]}")
    bad = False
    for what, items in (("missing from our image", cmp["missing"]), ("content changed", changed),
                        ("added but not ours", sorted(set(cmp["added"]) - ours)),
                        ("ours but not added", sorted(ours - set(cmp["added"])))):
        if items:
            print(f"FAIL {what}: {items}")
            bad = True
    if args.secpol_boot:
        # The script's bytes: each command is its name, then its arguments, each ending in a NUL.
        script = sh(f"cat {WORK}/y/proc/boot/startup-script").stdout
        push_at, slm_at = script.find(b"\0secpolpush\0"), script.find(b"\0/proc/boot/slm.cfg\0")
        launch = f"\0on\0-T\0{system_type()}\0slm\0".encode()
        if push_at == -1 or slm_at == -1 or push_at > slm_at:
            print(f"FAIL the image's boot script does not push the policy before SLM starts "
                  f"(secpolpush at {push_at}, slm.cfg at {slm_at})")
            bad = True
        elif (script.count(launch) != 1 or not push_at < script.find(launch) < slm_at
              or sh(f"test -f {WORK}/y/proc/boot/on", check=False).returncode != 0):
            print("FAIL the image's boot script does not start SLM through on -T, or on is not in it")
            bad = True
        else:
            print("secpol-boot: the image's boot script runs secpolpush, then starts SLM through on -T")
    if cmp["old_files"] < 60:
        print(f"FAIL read only {cmp['old_files']} quickstart files; the comparison read nothing useful")
        bad = True
    if bad:
        return 1

    data = sh(f"cat {WORK}/ifs-po.bin").stdout
    sh(f"cd /tmp && rm -r -- {WORK.removeprefix('/tmp/')}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    print(f"wrote {out} bytes={len(data)} sha256={hashlib.sha256(data).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
