#!/usr/bin/env python3
"""Pick a macOS audio device by its exact name for ffmpeg (Mac only).

The Mac's default input and output can be headphones or a Bluetooth headset, so the
host tools name the device they use and print that name in their logs:

  avfoundation   input (a microphone): ffmpeg -f avfoundation -i ":<name>"
  audiotoolbox   output (a speaker):   ffmpeg ... -f audiotoolbox -audio_device_index <n> -

  python3 -I host/macaudio.py        lists both, as ffmpeg reports them
"""
from __future__ import annotations

import ctypes
import re
import subprocess
import sys

AVF_LINE = re.compile(r"^\[AVFoundation[^\]]*\] \[(\d+)\] (.+)$")
ATB_LINE = re.compile(r"^\[AudioToolbox[^\]]*\] \[(\d+)\]\s+(.+)$")


def parse_avfoundation_inputs(text: str) -> list[str]:
    """Audio input names, in ffmpeg's index order, from `-list_devices true` output."""
    names: list[str] = []
    in_audio = False
    for line in text.splitlines():
        if "AVFoundation audio devices:" in line:
            in_audio = True
            continue
        if "AVFoundation video devices:" in line:
            in_audio = False
            continue
        m = AVF_LINE.match(line.strip())
        if in_audio and m:
            names.append(m.group(2).strip())
    return names


def parse_audiotoolbox_devices(text: str) -> list[tuple[int, str]]:
    """(index, "name, uid") for each CoreAudio device the audiotoolbox output lists."""
    out = []
    for line in text.splitlines():
        m = ATB_LINE.match(line.strip())
        if m:
            out.append((int(m.group(1)), m.group(2).strip()))
    return out


def audiotoolbox_index(text: str, name: str, uid: str | None = None) -> int:
    """The index of the device listed as exactly "name, uid" (or, with no uid, whose entry starts
    with "name, "; a name with a comma in it can then match another device)."""
    entries = parse_audiotoolbox_devices(text)
    if uid is not None:
        hits = [i for i, entry in entries if entry == f"{name}, {uid}"]
    else:
        hits = [i for i, entry in entries if entry.startswith(name + ", ")]
    if len(hits) != 1:
        raise LookupError(f"{len(hits)} CoreAudio devices named {name!r}")
    return hits[0]


def _ffmpeg_list(args: list[str]) -> str:
    p = subprocess.run(["ffmpeg", "-hide_banner", *args], capture_output=True, text=True, timeout=30)
    return p.stdout + p.stderr


def list_inputs() -> list[str]:
    return parse_avfoundation_inputs(_ffmpeg_list(["-f", "avfoundation", "-list_devices", "true", "-i", ""]))


def list_outputs_text() -> str:
    return _ffmpeg_list(["-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "0.05",
                         "-f", "audiotoolbox", "-list_devices", "true", "-"])


def input_spec(name: str) -> str:
    """The avfoundation input argument for the microphone named `name`; refuses unknown names."""
    names = list_inputs()
    if name not in names:
        raise LookupError(f"no audio input named {name!r}; ffmpeg lists {names}")
    return ":" + name


def output_index(name: str) -> int:
    """ffmpeg's audiotoolbox index of the output named exactly `name`, matched by its CoreAudio UID."""
    return audiotoolbox_index(list_outputs_text(), name, device_uid(coreaudio_device(name)))


# CoreAudio through ctypes (no extra packages): the mute flag and volume of one output
# device, so a test can unmute the cabin speaker for its run and put it back after.
def _fourcc(code: str) -> int:
    return int.from_bytes(code.encode("ascii"), "big")


class _Addr(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


_GLOBAL, _OUTPUT = _fourcc("glob"), _fourcc("outp")


def _ca():
    ca = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    ca.AudioObjectGetPropertyDataSize.argtypes = [ctypes.c_uint32, ctypes.POINTER(_Addr), ctypes.c_uint32,
                                                  ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    ca.AudioObjectGetPropertyData.argtypes = [ctypes.c_uint32, ctypes.POINTER(_Addr), ctypes.c_uint32,
                                              ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
    ca.AudioObjectSetPropertyData.argtypes = [ctypes.c_uint32, ctypes.POINTER(_Addr), ctypes.c_uint32,
                                              ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
    cf.CFStringGetCString.restype = ctypes.c_bool
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    return ca, cf


def coreaudio_device(name: str) -> int:
    """The CoreAudio object id of the device named exactly `name`."""
    ca, cf = _ca()
    addr = _Addr(_fourcc("dev#"), _GLOBAL, 0)
    size = ctypes.c_uint32(0)
    if ca.AudioObjectGetPropertyDataSize(1, ctypes.byref(addr), 0, None, ctypes.byref(size)) != 0:
        raise OSError("CoreAudio: cannot list devices")
    ids = (ctypes.c_uint32 * (size.value // 4))()
    if ca.AudioObjectGetPropertyData(1, ctypes.byref(addr), 0, None, ctypes.byref(size), ids) != 0:
        raise OSError("CoreAudio: cannot list devices")
    hits = []
    for dev in ids:
        naddr = _Addr(_fourcc("lnam"), _GLOBAL, 0)
        ref = ctypes.c_void_p()
        nsize = ctypes.c_uint32(ctypes.sizeof(ref))
        if ca.AudioObjectGetPropertyData(dev, ctypes.byref(naddr), 0, None, ctypes.byref(nsize), ctypes.byref(ref)) != 0:
            continue
        buf = ctypes.create_string_buffer(512)
        ok = ref.value and cf.CFStringGetCString(ref, buf, 512, 0x08000100)
        if ref.value:
            cf.CFRelease(ref)
        if ok and buf.value.decode("utf-8") == name:
            hits.append(int(dev))
    if len(hits) != 1:
        raise LookupError(f"{len(hits)} CoreAudio devices named {name!r}")
    return hits[0]


def device_uid(dev: int) -> str:
    """A CoreAudio device's UID string (stable across reconnects, unlike ffmpeg's index)."""
    ca, cf = _ca()
    addr = _Addr(_fourcc("uid "), _GLOBAL, 0)
    ref = ctypes.c_void_p()
    size = ctypes.c_uint32(ctypes.sizeof(ref))
    if ca.AudioObjectGetPropertyData(dev, ctypes.byref(addr), 0, None, ctypes.byref(size), ctypes.byref(ref)) != 0 \
            or not ref.value:
        raise OSError("CoreAudio: cannot read the device UID")
    buf = ctypes.create_string_buffer(512)
    ok = cf.CFStringGetCString(ref, buf, 512, 0x08000100)
    cf.CFRelease(ref)
    if not ok:
        raise OSError("CoreAudio: device UID is not a C string")
    return buf.value.decode("utf-8")


def output_mute(dev: int, value: bool | None = None) -> bool:
    """Reads the output mute flag, after setting it when `value` is given."""
    ca, _ = _ca()
    addr = _Addr(_fourcc("mute"), _OUTPUT, 0)
    if value is not None:
        v = ctypes.c_uint32(1 if value else 0)
        if ca.AudioObjectSetPropertyData(dev, ctypes.byref(addr), 0, None, 4, ctypes.byref(v)) != 0:
            raise OSError("CoreAudio: cannot set mute")
    out = ctypes.c_uint32(9)
    size = ctypes.c_uint32(4)
    if ca.AudioObjectGetPropertyData(dev, ctypes.byref(addr), 0, None, ctypes.byref(size), ctypes.byref(out)) != 0:
        raise OSError("CoreAudio: cannot read mute")
    return out.value == 1


def output_volume(dev: int) -> float:
    ca, _ = _ca()
    addr = _Addr(_fourcc("volm"), _OUTPUT, 0)
    out = ctypes.c_float(-1)
    size = ctypes.c_uint32(4)
    if ca.AudioObjectGetPropertyData(dev, ctypes.byref(addr), 0, None, ctypes.byref(size), ctypes.byref(out)) != 0:
        raise OSError("CoreAudio: cannot read volume")
    return float(out.value)


def main() -> int:
    print("inputs (avfoundation):")
    for i, n in enumerate(list_inputs()):
        print(f"  [{i}] {n}")
    print("devices (audiotoolbox output; input-only devices are listed too):")
    for i, entry in parse_audiotoolbox_devices(list_outputs_text()):
        print(f"  [{i}] {entry}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
