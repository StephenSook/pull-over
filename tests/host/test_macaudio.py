"""Parse ffmpeg's macOS device listings without running ffmpeg (no Mac needed)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))

import macaudio  # noqa: E402

AVF = """\
[AVFoundation indev @ 0x1] AVFoundation video devices:
[AVFoundation indev @ 0x1] [0] Built-in Camera
[AVFoundation indev @ 0x1] [1] Capture screen 0
[AVFoundation indev @ 0x1] AVFoundation audio devices:
[AVFoundation indev @ 0x1] [0] USB Headset Microphone
[AVFoundation indev @ 0x1] [1] MacBook Pro Microphone
[in#0 @ 0x2] Error opening input: Input/output error
"""

ATB = """\
[AudioToolbox @ 0x3] CoreAudio devices:
[AudioToolbox @ 0x3] [0]                 Headset, 00-11-22:input
[AudioToolbox @ 0x3] [1]                         (null), AppleUSBAudioEngine:Vendor, Inc.:Headset:X:1
[AudioToolbox @ 0x3] [2]         MacBook Pro Microphone, BuiltInMicrophoneDevice
[AudioToolbox @ 0x3] [3]           MacBook Pro Speakers, BuiltInSpeakerDevice
[AudioToolbox @ 0x3] [4]                 Headset, USB, 0A-0B-0C:output
"""


def test_inputs_are_the_audio_section_in_index_order():
    assert macaudio.parse_avfoundation_inputs(AVF) == ["USB Headset Microphone", "MacBook Pro Microphone"]


def test_output_index_matches_the_exact_name_before_the_uid():
    assert macaudio.audiotoolbox_index(ATB, "MacBook Pro Speakers") == 3
    assert macaudio.audiotoolbox_index(ATB, "MacBook Pro Microphone") == 2
    # A uid that itself holds ", " does not make a name match.
    assert [i for i, _ in macaudio.parse_audiotoolbox_devices(ATB)] == [0, 1, 2, 3, 4]


def test_output_index_with_a_uid_matches_name_and_uid_exactly():
    assert macaudio.audiotoolbox_index(ATB, "Headset", "00-11-22:input") == 0
    assert macaudio.audiotoolbox_index(ATB, "Headset, USB", "0A-0B-0C:output") == 4
    # Without the UID, "Headset" would also match the device named "Headset, USB".
    with pytest.raises(LookupError):
        macaudio.audiotoolbox_index(ATB, "Headset")
    with pytest.raises(LookupError):
        macaudio.audiotoolbox_index(ATB, "Headset", "0A-0B-0C:output")


@pytest.mark.parametrize("name", ["MacBook Pro", "Speakers", "Vendor"])
def test_output_index_refuses_a_partial_name(name):
    with pytest.raises(LookupError):
        macaudio.audiotoolbox_index(ATB, name)
