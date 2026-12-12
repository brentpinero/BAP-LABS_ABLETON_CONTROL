"""
als_import.py — Ableton Live sets (.als) into the native project document (plan Phase 2).

    python daw_project/als_import.py set.als out_dir          # import one set, print its report
    python daw_project/als_import.py --survey list.txt out_dir  # import every set listed (one path
                                                              # per line), write survey.json

What comes across (Live 11/12 files; arrangement view):
    tempo, time signature; tracks with names, faders, pan, mute; groups; returns and sends
    MIDI clips with their notes, loops unrolled into the notes that actually play
    audio clips (file, position, start offset, gain), loops unrolled into clips
    VST3 plugins that are installed here, with their saved state as a preset blob; the master chain
What is kept but cannot play yet (so nothing is dropped silently):
    Live's own devices, racks with parallel chains, VST2/AU plugins and plugins not installed
    here: switched-off placeholder devices that say what they were
    warped audio that needs stretching, and transposed audio: the clip records what it needs
    (`source_bpm`, `warp_markers`, `pitch`); the engine applies them when it can
    automation of faders, pan, sends, the master volume and imported plugins' parameters
What is only counted in the report: session-view clips, and automation of what did not come
across (Live's own devices, tempo: the project has one tempo).

The project uses Live's pan law (`pan_law: "0+3"`), so faders mean what they meant in Live.
Audio files are referenced where they are, not copied.
"""
from __future__ import annotations

import gzip
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterator, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from project import Project, ProjectError, put_blob  # noqa: E402
from song import PLUGIN_DIRS  # noqa: E402

FADER_FLOOR_DB = -70.0        # Live's fader and sends bottom out here: treated as off


def _v(element: Optional[ET.Element], path: str, default=None):
    """The Value attribute at `path` under `element`."""
    found = element.find(path) if element is not None else None
    return default if found is None or found.get("Value") is None else found.get("Value")


def _f(element, path, default=0.0) -> float:
    return float(_v(element, path, default))


def _db(gain: float) -> float:
    return round(max(FADER_FLOOR_DB, 20.0 * math.log10(max(gain, 1e-9))), 4)


def _passes(length: float, loop_on: bool, loop_start: float, loop_end: float, start_relative: float) -> Iterator[tuple]:
    """How a clip of `length` reads its content: (time in the clip, content position, duration)
    for each pass. Without a loop there is one pass from the start marker; with one, content
    runs from the start position to the loop end, then round the loop until the clip ends."""
    if not loop_on or loop_end <= loop_start:
        yield 0.0, loop_start, length
        return
    at, content = 0.0, loop_start + start_relative
    while at < length - 1e-9:
        span = min(loop_end - content, length - at)
        if span <= 0:                                      # a start position past the loop end
            content = loop_start
            continue
        yield at, content, span
        at, content = at + span, loop_start


def _installed_vst3() -> dict:
    """Installed VST3 bundles by lower-case name, also without spaces ("Serum 2" -> Serum2.vst3)."""
    found: dict = {}
    for root in PLUGIN_DIRS:
        for bundle in sorted(Path(root).expanduser().rglob("*.vst3")):
            for key in (bundle.stem.lower(), bundle.stem.lower().replace(" ", "")):
                found.setdefault(key, str(bundle))
    return found


def _vstpreset(class_id: str, component: bytes, controller: bytes) -> bytes:
    """A .vstpreset holding a VST3 component state and, when there is one, a controller state."""
    chunks = [(b"Comp", component)] + ([(b"Cont", controller)] if controller else [])
    body = b"".join(data for _, data in chunks)
    out = b"VST3" + (1).to_bytes(4, "little") + class_id.encode("ascii") + (48 + len(body)).to_bytes(8, "little") + body
    out += b"List" + len(chunks).to_bytes(4, "little")
    offset = 48
    for name, data in chunks:
        out += name + offset.to_bytes(8, "little") + len(data).to_bytes(8, "little")
        offset += len(data)
    return out


def _hex(element: Optional[ET.Element]) -> bytes:
    return bytes.fromhex("".join((element.text or "").split())) if element is not None else b""


# ---- Live's own devices that the engine has a stand-in for (daw_engine/devices.h) ----------------
EQ_TYPES = ("lowcut48", "lowcut12", "lowshelf", "bell", "notch", "highshelf", "highcut12", "highcut48")
CHANNEL_MODES = ("left", "stereo", "right", "swap")
ANALYSERS = ("swiss army meter", "span", "spectrumanalyzer", "tuner")    # they measure; the audio passes untouched
KEYED_ONLY = ("gmaudio-ducker", "gmaudio ducker")      # Max for Live devices that only act on a key signal from another track


def _on(element: ET.Element, path: str) -> bool:
    return _v(element, path + "/Manual", "false") == "true"


def _switched_on(device: ET.Element, macros: Optional[list] = None) -> bool:
    """Whether a device is on. In a rack its switch may be mapped to a macro knob (saved as a MIDI
    mapping on channel 16, the controller being the macro's number); the saved switch then keeps
    its old value and the knob decides: on from the mapping's Min upward (and up to its Max when
    that is not below Min). Read from one set, where knobs at 0 with Min 1 had the devices off."""
    on = _v(device, "On/Manual", "true") == "true"
    key = device.find("On/KeyMidi")
    if macros is None or key is None or _v(key, "Channel") != "16" or _v(key, "IsNote") == "true":
        return on
    index = int(_f(key, "NoteOrController", -1))
    if not 0 <= index < len(macros):
        return on
    low, high = _f(device, "On/MidiCCOnOffThresholds/Min", 64.0), _f(device, "On/MidiCCOnOffThresholds/Max", 127.0)
    return low <= macros[index] and (high < low or macros[index] <= high)


def _device_file(device: ET.Element) -> str:
    """The file a Max for Live device was loaded from ("Some Device.amxd"), or ""."""
    for path in ("SourceContext/Value/BranchSourceContext/OriginalFileRef/FileRef/Path",
                 "PatchSlot/Value/MxPatchRef/FileRef/Path", "PatchSlot/Value/MxPatchRef/FileRef/Name"):
        if value := _v(device, path):
            return value.rsplit("/", 1)[-1]
    return ""


def stand_in(device: ET.Element, name: str) -> Optional[dict]:
    """{"kind", "params"} of the engine device that stands in for one of Live's, or None where
    there is none yet. The set stores real units (Hz, dB, linear gain), which carry straight over.
    Not covered: Utility's mid/side balance and legacy gain, EQ Eight's left/right and mid/side modes
    and its Live 8 shelf scaling, and a Compressor that is keyed from another track, uses the
    "Lin" envelope, auto release or the Expand model, or is a legacy one set to act, and a Saturator
    with any Colour amount set, a volume ducker keyed from anything but one track's output, or one of the Bass Shaper and Waveshaper types. EQ Eight's oversampling
    ("Precision") is not copied: such an EQ plays, a little off in the top octave."""
    if any(name.lower() == a or name.lower().startswith(a + " ") for a in ANALYSERS):     # the name, or "<name> 5.3.amxd"
        return {"kind": "passthrough", "params": {}}
    if any(k in name.lower() for k in KEYED_ONLY):
        return _ducker(device)
    if device.tag in ("OriginalSimpler", "DrumCell"):
        return _sampler(device)
    if device.tag == "StereoGain" and _v(device, "MidSideBalanceOn", "false") == "false" and _v(device, "LegacyMode", "false") == "false":
        return {"kind": "utility", "params": {
            "channel_mode": CHANNEL_MODES[int(_f(device, "ChannelMode/Manual", 1))],
            "invert_left": _on(device, "PhaseInvertL"), "invert_right": _on(device, "PhaseInvertR"),
            "width": _f(device, "StereoWidth/Manual", 1.0), "mono": _on(device, "Mono"),
            "bass_mono": _on(device, "BassMono"), "bass_mono_hz": _f(device, "BassMonoFrequency/Manual", 120.0),
            "balance": _f(device, "Balance/Manual", 0.0), "gain_db": round(20.0 * math.log10(max(_f(device, "Gain/Manual", 1.0), 1e-9)), 4),
            "mute": _on(device, "Mute"), "dc_filter": _on(device, "DcFilter")}}
    if device.tag == "Eq8" and _v(device, "Mode", "0") == "0" and device.find("Bands.0/ParameterA") is not None \
            and _v(device, "Live8ShelfScaleLegacyMode", "false") == "false":
        bands = []
        for band in (device.find(f"Bands.{i}/ParameterA") for i in range(8)):
            if band is not None and _on(band, "IsOn"):
                bands.append({"type": EQ_TYPES[int(_f(band, "Mode/Manual", 3))], "hz": _f(band, "Freq/Manual", 1000.0),
                              "gain_db": _f(band, "Gain/Manual", 0.0), "q": _f(band, "Q/Manual", 0.7071)})
        return {"kind": "eq", "params": {"output_gain_db": _f(device, "GlobalGain/Manual", 0.0),
                                         "scale": _f(device, "Scale/Manual", 1.0), "bands": bands,
                                         "adaptive_q": _on(device, "AdaptiveQ"),
                                         "adaptive_q_factor": _f(device, "AdaptiveQFactor", 1.12),
                                         "adaptive_q_shelves": _v(device, "AdaptiveQAffectsShelves", "false") == "true"}}
    if device.tag == "Compressor2":
        return _compressor(device)
    if device.tag == "Saturator" and device.find("PreDrive/Manual") is not None:
        curve = SATURATOR_CURVES[int(_f(device, "Type/Manual", 0))]
        coloured = _on(device, "ColorOn") and (_f(device, "BaseDrive/Manual", 0.0) != 0.0 or _f(device, "ColorDepth/Manual", 0.0) != 0.0)
        if curve is None or coloured:
            return None
        return {"kind": "saturator", "params": {
            "type": curve, "drive_db": _f(device, "PreDrive/Manual", 0.0), "dc_filter": _on(device, "PreDcFilter"),
            "output_clip": ("none", "soft", "hard")[int(_f(device, "PostClip/Manual", 0))],
            "output_db": _f(device, "PostDrive/Manual", 0.0), "mix": _f(device, "DryWet/Manual", 1.0)}}
    return None


# Live's order; None where the engine has no curve yet (Bass Shaper, Waveshaper)
SATURATOR_CURVES = ("analog_clip", "soft_sine", None, "medium_curve", "hard_curve", "sinoid_fold", "digital_clip", None)


SIDECHAIN_EQ = ("lowshelf", "bell", "highshelf", "lowpass", "peak", "highpass")       # Live's order


def _m(element: ET.Element, path: str, default=0.0):
    """A setting at `path`: its Manual value where it has one (an automatable parameter), else its
    own; a number unless `default` is text."""
    node = element.find(path)
    node = node.find("Manual") if node is not None and node.find("Manual") is not None else node
    value = default if node is None or node.get("Value") is None else node.get("Value")
    return value if isinstance(default, str) else float(value)


def _sampler(device: ET.Element) -> Optional[dict]:
    """The engine sampler standing in for a Simpler in one-shot mode or a Drum Cell in trigger
    mode, playing one sample that is on disk; None for anything else. Not covered: Simpler's
    classic and slicing modes, a one-shot that stops with its key ("Gate"), its filter, pitch envelope, LFO, pan and warping, several samples
    in one Simpler, and Drum Cell's gate mode, filter (below 20 kHz) and built-in effects."""
    ref = next(iter(device.iter("SampleRef")), None)
    file = _v(ref, "FileRef/Path", "") if ref is not None else ""
    frames = int(_f(ref, "DefaultDuration", 0)) if ref is not None else 0
    if not file or not Path(file).is_file() or frames <= 0:
        return None                                              # no sample loaded, or it is gone
    if device.tag == "DrumCell":
        effects = ("PitchEnvelope", "SubOsc", "Noise", "Punch", "Fm", "RingMod")
        if (_m(device, "Voice_Envelope_Mode") != 0 or _m(device, "Effect_StretchFactor", 1.0) != 1.0
                or (_m(device, "Voice_Filter_On", "false") == "true" and _m(device, "Voice_Filter_Frequency", 22000.0) < 20000.0)
                or (_m(device, "Effect_On", "false") == "true" and any(_m(device, f"Effect_{e}Amount") for e in effects))):
            return None
        start = round(_m(device, "Voice_PlaybackStart") * frames)
        end = min(frames, start + round(_m(device, "Voice_PlaybackLength", 1.0) * frames))
        if end <= start:                                   # a slice of no length: the engine reads that as "to the end"
            return None
        return {"kind": "sampler", "params": {
            "file": file, "root": 60, "start": start, "end": end,
            "transpose": _m(device, "Voice_Transpose") + _m(device, "Voice_Detune") / 100.0,
            "gain_db": round(_m(device, "Volume") + 20.0 * math.log10(max(_m(device, "Voice_Gain", 1.0), 1e-9)), 4),
            "velocity_to_volume": _m(device, "Voice_VelocityToVolume"),
            "fade_in_ms": _m(device, "Voice_Envelope_Attack") * 1000.0,
            "hold_ms": _m(device, "Voice_Envelope_Hold") * 1000.0, "decay_ms": _m(device, "Voice_Envelope_Decay") * 1000.0,
            # a slice that stops short of the sample's end is faded out over its last 10 ms
            "fade_out_ms": 10.0 if end < frames else 0.0, "fade_out_curve": "cosine", "voices": 1}}
    parts = device.findall("Player/MultiSampleMap/SampleParts/MultiSamplePart")
    if (len(parts) != 1 or _m(device, "Globals/PlaybackMode") != 1 or _m(device, "Filter/IsOn", "false") == "true" or _m(device, "Pitch/Envelope/IsOn", "false") == "true"
            or _m(parts[0], "SampleWarpProperties/IsWarped", "false") == "true" or _m(device, "VolumeAndPan/Panorama") != 0
            or _m(parts[0], "Panorama") != 0 or _m(device, "VolumeAndPan/OneShotEnvelope/SustainMode") != 0):
        return None
    one_shot = "VolumeAndPan/OneShotEnvelope/"
    return {"kind": "sampler", "params": {
        "file": file, "root": int(_m(parts[0], "RootKey", 60)), "start": int(_m(parts[0], "SampleStart")),
        "end": min(frames, int(_m(parts[0], "SampleEnd", frames - 1)) + 1),
        "transpose": _m(device, "Pitch/TransposeKey") + _m(device, "Pitch/TransposeFine") / 100.0,
        "gain_db": round(_m(device, "VolumeAndPan/Volume") + 20.0 * math.log10(max(_m(parts[0], "Volume", 1.0), 1e-9)), 4),
        "velocity_to_volume": _m(device, "VolumeAndPan/VolumeVelScale"),
        "fade_in_ms": _m(device, one_shot + "FadeInTime"), "fade_out_ms": _m(device, one_shot + "FadeOutTime", 0.1), "voices": 1}}


def _ducker(device: ET.Element) -> Optional[dict]:
    """A GMaudio Ducker. Measured in Live 12.4: with no key routed it passes the audio. With one,
    {"kind": "ducker", "params", "sidechain": the key's track}, for the key taken at a track's
    output and the device's curve, envelope mode and polarity as loaded (the only ones recorded)."""
    targets = [t.get("Value", "") for r in device.iter("MxDInRoutable") for t in r.iter("Target")]
    routed = [t for t in targets if not t.endswith("/None")]
    if not routed:
        return {"kind": "passthrough", "params": {}}
    where = re.fullmatch(r"AudioIn/Track\.(\d+)/TrackOut", routed[0])
    params = ducker_params(device)
    if len(routed) != 1 or where is None or params is None:
        return None
    return {"kind": "ducker", "sidechain": f"t{where.group(1)}", "params": params}


def ducker_params(device: ET.Element) -> Optional[dict]:
    """The ducker stand-in's settings from a GMaudio Ducker's knobs; None for a curve, envelope mode
    or polarity that was not recorded. The knobs are stored as positions: Hold runs 1 to 1000 ms
    along a cube and Release 10 to 1000 ms along a square (both checked against Live's display)."""
    knobs = {_v(p, "ShortName", ""): _f(p, "Timeable/Manual", 0.0) for p in device.iter() if p.tag.startswith("MxD") and p.tag.endswith("Parameter")}
    if not {"Amount", "Hold", "Release"} <= set(knobs) or any(knobs.get(k, 0.0) != 0.0 for k in ("Curve", "Envelope Mode", "Invert")):
        return None
    return {"amount": knobs["Amount"] / 100.0, "hold_ms": round(1.0 + 999.0 * ((knobs["Hold"] - 1.0) / 999.0) ** 3, 3),
            "release_ms": round(10.0 + 990.0 * ((knobs["Release"] - 10.0) / 990.0) ** 2, 3)}


def _compressor(device: ET.Element) -> Optional[dict]:
    """Measured in Live 12.4: a Compressor keyed from "No Input" passes its audio unchanged whatever
    else is set, and so does a legacy one whose threshold is 0 dB or above (for audio below full scale)."""
    if device.find("Threshold/Manual") is None:
        return None                                                                      # nothing to read
    keyed = _on(device, "SideChain/OnOff")
    threshold = _f(device, "Threshold/Manual", 1.0)                                    # linear
    if keyed:
        return {"kind": "passthrough", "params": {}} if _v(device, "SideChain/RoutedInput/Routable/Target", "") == "AudioIn/None" else None
    if _v(device, "Live8LegacyMode", "false") == "true":
        return {"kind": "passthrough", "params": {}} if threshold >= 1.0 else None
    model = int(_f(device, "Model/Manual", 0))
    if model not in (0, 1) or _v(device, "LogEnvelope/Manual", "true") != "true" or _on(device, "AutoReleaseControlOnOff"):
        return None
    params = {"threshold_db": round(20.0 * math.log10(max(threshold, 1e-10)), 4), "ratio": min(_f(device, "Ratio/Manual", 4.0), 1e6),
              "attack_ms": _f(device, "Attack/Manual", 1.0), "release_ms": _f(device, "Release/Manual", 30.0),
              "knee_db": _f(device, "Knee/Manual", 6.0), "model": ("peak", "rms")[model],
              "lookahead_ms": (0.0, 1.0, 10.0)[int(_f(device, "LookAhead/Manual", 0))],
              "output_db": _f(device, "Gain/Manual", 0.0), "makeup": _on(device, "GainCompensation"),
              "mix": _f(device, "DryWet/Manual", 1.0)}
    if _on(device, "SideChainEq_On"):
        kind = SIDECHAIN_EQ[int(_f(device, "SideChainEq_Mode/Manual", 5))]
        if kind == "peak":
            return None                                                                  # not fitted yet
        params["sidechain_eq"] = {"type": kind, "hz": _f(device, "SideChainEq_Freq/Manual", 80.0),
                                  "q": _f(device, "SideChainEq_Q/Manual", 0.7071), "gain_db": _f(device, "SideChainEq_Gain/Manual", 0.0)}
    return {"kind": "compressor", "params": params}


class _Import:
    def __init__(self, path: Path, directory: Path):
        if path.stat().st_size == 0:
            raise ProjectError(f"{path.name} is empty (a cloud placeholder that was never downloaded?)")
        self.root = ET.parse(gzip.open(path)).getroot()
        self.live = self.root.find("LiveSet")
        self.directory, self.source = directory, path
        self.installed = _installed_vst3()
        self.project = Project.new()
        self.targets: dict = {}       # Live automation target id -> (record id or a maker of it, param, value conversion)
        self.points = 0               # envelopes imported so far (numbers their points' ids)
        self.housekeeping: set = set()   # the master's tempo and time-signature targets
        self.report = {"creator": self.root.get("Creator"), "tracks": {}, "clips": {"midi": 0, "audio": 0},
                       "notes": 0, "missing_audio_files": 0,
                       "audio_needs": {"nothing": 0, "source_bpm": 0, "warp_markers": 0, "pitch": 0},
                       "devices": {"plugin": 0, "native": 0, "placeholder": 0}, "placeholders": {}, "sends": 0,
                       "automation_envelopes": 0,
                       "not_imported": {"session_clips": 0, "automation_envelopes": 0, "tempo_changes": False}}

    # ---- automation -----------------------------------------------------------------------
    def target(self, control: Optional[ET.Element], owner: str, param: str, convert) -> None:
        """Remembers that envelopes aimed at this Live control automate `param` of record `owner`;
        `convert` turns Live's value into ours (a gain into dB)."""
        automation = control.find("AutomationTarget") if control is not None else None
        if automation is not None:
            self.targets[automation.get("Id")] = (owner, param, convert)

    def envelopes(self, track: ET.Element) -> None:
        """A track's automation envelopes as points, where their target came across."""
        for envelope in track.findall("AutomationEnvelopes/Envelopes/AutomationEnvelope"):
            if _v(envelope, "EnvelopeTarget/PointeeId") in self.housekeeping:
                continue                                   # every set has these; tempo changes are reported apart
            known = self.targets.get(_v(envelope, "EnvelopeTarget/PointeeId"))
            events =[(max(0.0, float(e.get("Time"))), float(e.get("Value"))) for e in envelope.findall("Automation/Events/FloatEvent")]
            if known is None or not events:
                self.report["not_imported"]["automation_envelopes"] += 1
                continue
            owner, param, convert = known
            if not isinstance(owner, str):                 # a send that was off: it exists now that it is automated
                owner = owner()
            # Live writes the value before the song as an event far in the past (clamped to 0 above);
            # when the song also has an event at 0, that one is the value there
            if len(events) > 1 and events[1][0] == 0.0:
                events = events[1:]
            for n, (time, value) in enumerate(events):     # two events at one time are a step: ids keep their order
                self.project.add("point", id=f"p{self.points}_{n:05d}", target=owner, param=param, time=time, value=convert(value))
            self.points += 1
            self.report["automation_envelopes"] += 1

    # ---- devices --------------------------------------------------------------------------
    def keyable(self) -> set:
        """The tracks a device can take its key from: every track of the set but the groups."""
        if not hasattr(self, "_keyable"):
            self._keyable = {f"t{t.get('Id')}" for name in ("Tracks", "ReturnTracks") for t in self.live.findall(f"{name}/*") if t.tag != "GroupTrack"}
        return self._keyable

    def devices(self, owner: str, chain: Optional[ET.Element], prefix: str) -> None:
        """The devices of a Live device chain onto `owner`, flattening racks that hold one chain."""
        order = 0

        def walk(devices: Optional[ET.Element], macros: Optional[list] = None, live: bool = True) -> None:
            nonlocal order
            for device in list(devices) if devices is not None else []:
                branches = device.findall("Branches/*")
                if len(branches) == 1:                     # a rack with one chain is just its devices
                    knobs = [_f(knob, "Manual") for i in range(128) if (knob := device.find(f"MacroControls.{i}")) is not None]
                    walk(branches[0].find("DeviceChain/*/Devices"), knobs, live and _switched_on(device, macros))
                    continue
                fields = self.plugin(device, live and _switched_on(device, macros))
                if "sidechain" in fields and (fields["sidechain"] == owner or fields["sidechain"] not in self.keyable()):
                    # keyed from a group, a track that is gone, or itself: the engine cannot tap those
                    fields = {"plugin": {"format": "live", "name": fields["plugin"]["was"]}, "enabled": False, "was_enabled": fields["enabled"]}
                kind = "plugin" if "bundle" in fields["plugin"] else "native" if fields["plugin"]["format"] == "native" else "placeholder"
                self.report["devices"][kind] += 1
                if kind == "placeholder":
                    why = fields["plugin"]["name"]
                    self.report["placeholders"][why] = self.report["placeholders"].get(why, 0) + 1
                self.project.add("device", id=f"{prefix}{order}", track=owner, order=float(order), **fields)
                if "bundle" in fields["plugin"]:           # its parameters can be automated: by plugin parameter id
                    for parameter in device.findall("ParameterList/PluginFloatParameter"):
                        self.target(parameter.find("ParameterValue"), f"{prefix}{order}", f"#{_v(parameter, 'ParameterId')}", float)
                order += 1

        walk(chain)

    def plugin(self, device: ET.Element, on: bool = True) -> dict:
        """Fields for one Live device: a playable plugin, one of the engine's own devices standing
        in for it, or a switched-off placeholder. `on`: whether it is on in the set (its own
        switch, the rack it sits in, a macro knob that drives the switch)."""
        info = device.find("PluginDesc/Vst3PluginInfo")
        if info is not None:
            name = _v(info, "Name", "")
            bundle = self.installed.get(name.lower()) or self.installed.get(name.lower().replace(" ", ""))
            if not bundle:                                 # installed under "<vendor> <name>", if exactly one is
                with_vendor = {b for stem, b in self.installed.items() if stem.endswith(" " + name.lower())}
                bundle = with_vendor.pop() if len(with_vendor) == 1 else None
            if bundle:
                uid = b"".join(int(_v(info, f"Uid/Fields.{i}", 0)).to_bytes(4, "big", signed=True) for i in range(4))
                state = _hex(info.find("Preset/Vst3Preset/ProcessorState"))
                fields = {"plugin": {"format": "vst3", "bundle": bundle, "class_name": name}, "enabled": on}
                if state:
                    preset = _vstpreset(uid.hex().upper(), state, _hex(info.find("Preset/Vst3Preset/ControllerState")))
                    fields["state"] = put_blob(self.directory, preset)
                return fields
            what = {"format": "vst3", "name": name, "missing": True}
        elif device.find("PluginDesc/VstPluginInfo") is not None:
            what = {"format": "vst2", "name": _v(device, "PluginDesc/VstPluginInfo/PlugName", "")}
        elif device.find("PluginDesc/AuPluginInfo") is not None:
            what = {"format": "au", "name": _v(device, "PluginDesc/AuPluginInfo/Name", "")}
        else:
            what = {"format": "live", "name": device.tag}  # Live's own device, or a rack of parallel chains
        if found := stand_in(device, _device_file(device) if device.tag.startswith("MxDevice") else what["name"]):
            return {"plugin": {"format": "native", "kind": found["kind"], "was": what["name"]},
                    "params": found["params"], "enabled": on, **({"sidechain": found["sidechain"]} if "sidechain" in found else {})}
        return {"plugin": what, "enabled": False, "was_enabled": on}

    # ---- clips ----------------------------------------------------------------------------
    def midi_clip(self, track: str, clip: ET.Element, cid: str) -> None:
        start, end = _f(clip, "CurrentStart"), _f(clip, "CurrentEnd")
        self.project.add("clip", id=cid, track=track, start=start, length=end - start, type="midi",
                         name=_v(clip, "Name", ""), **({"mute": True} if _v(clip, "Disabled") == "true" else {}))
        notes = [(int(_v(key, "MidiKey", 60)), float(n.get("Time")), float(n.get("Duration")), float(n.get("Velocity", 100)))
                 for key in clip.findall("Notes/KeyTracks/KeyTrack") for n in key.findall("Notes/MidiNoteEvent")
                 if n.get("IsEnabled", "true") == "true"]
        count = 0
        for at, content, span in _passes(end - start, _v(clip, "Loop/LoopOn") == "true", _f(clip, "Loop/LoopStart"),
                                        _f(clip, "Loop/LoopEnd"), _f(clip, "Loop/StartRelative")):
            for pitch, time, duration, velocity in notes:
                if content <= time < content + span:
                    self.project.add("note", id=f"{cid}n{count}", clip=cid, pitch=pitch, start=at + time - content,
                                     length=min(duration, end - start - (at + time - content)),
                                     velocity=max(1, min(127, round(velocity))))
                    count += 1
        self.report["clips"]["midi"] += 1
        self.report["notes"] += count

    def audio_clip(self, track: str, clip: ET.Element, cid: str, tempo: float) -> None:
        start, end = _f(clip, "CurrentStart"), _f(clip, "CurrentEnd")
        file = _v(clip, "SampleRef/FileRef/Path", "")
        warped = _v(clip, "IsWarped") == "true"
        markers = [(float(m.get("BeatTime")), float(m.get("SecTime"))) for m in clip.findall("WarpMarkers/WarpMarker")]

        def seconds(content: float) -> float:
            """Where a content position is in the file: beats through the warp markers, or already seconds."""
            if not warped or len(markers) < 2:
                return content
            (b0, s0), (b1, s1) = next(((a, b) for a, b in zip(markers, markers[1:]) if content < b[0]), markers[-2:])
            return s0 + (content - b0) * (s1 - s0) / (b1 - b0) if b1 != b0 else s0

        # What the clip needs beyond playing the file as it is. A warped clip follows the song's
        # tempo: `source_bpm` is the file's own tempo when the markers give one, `warp_markers`
        # ([beat, second] pairs) when it varies; `pitch` is its transposition in semitones.
        needs: dict = {}
        if warped:
            bpm = [(b1 - b0) / (s1 - s0) * 60.0 for (b0, s0), (b1, s1) in zip(markers, markers[1:]) if s1 > s0]
            if bpm and max(bpm) - min(bpm) > 1e-3 * max(bpm):
                needs["warp_markers"] = [[b, s] for b, s in markers]
            elif bpm and abs(bpm[0] / tempo - 1.0) > 1e-3:
                needs["source_bpm"] = round(bpm[0], 6)
            pitch = _f(clip, "PitchCoarse") + _f(clip, "PitchFine") / 100.0
            if pitch:
                needs["pitch"] = pitch
        fields = {"track": track, "type": "audio", "file": file, "gain_db": _db(_f(clip, "SampleVolume", 1.0)),
                  "name": _v(clip, "Name", ""), **({"mute": True} if _v(clip, "Disabled") == "true" else {}),
                  **needs, **({} if Path(file).exists() else {"missing": True})}
        unit = 1.0 if warped else tempo / 60.0             # content is in beats when warped, else seconds
        loop = (_v(clip, "Loop/LoopOn") == "true", _f(clip, "Loop/LoopStart") * unit, _f(clip, "Loop/LoopEnd") * unit,
                _f(clip, "Loop/StartRelative") * unit)
        for i, (at, content, span) in enumerate(_passes(end - start, *loop)):
            self.project.add("clip", id=cid if i == 0 else f"{cid}r{i}", start=start + at, length=span,
                             offset=round(max(0.0, seconds(content / unit)), 6), **fields)
        self.report["clips"]["audio"] += 1
        for need in needs:
            self.report["audio_needs"][need] += 1
        self.report["audio_needs"]["nothing"] += not needs
        self.report["missing_audio_files"] += "missing" in fields

    # ---- the set --------------------------------------------------------------------------
    def run(self) -> dict:
        live, p = self.live, self.project
        master = live.find("MainTrack") if live.find("MainTrack") is not None else live.find("MasterTrack")
        mixer = master.find("DeviceChain/Mixer")
        tempo = _f(mixer, "Tempo/Manual", 120.0)
        signature = int(_f(mixer, "TimeSignature/Manual", 201))     # 99 * log2(denominator) + numerator - 1
        with p.transaction("als_import", self.source.name):
            p.set("project", tempo=tempo, time_sig=[signature % 99 + 1, 2 ** (signature // 99)], pan_law="0+3",
                  master_volume_db=_db(_f(mixer, "Volume/Manual", 1.0)))
            self.devices("project", master.find("DeviceChain/DeviceChain/Devices"), "dm")
            tracks = list(live.find("Tracks")) + list(live.find("ReturnTracks") if live.find("ReturnTracks") is not None else [])
            returns = [f"t{t.get('Id')}" for t in tracks if t.tag == "ReturnTrack"]
            kinds = {"GroupTrack": "group", "ReturnTrack": "return"}
            for order, track in enumerate(tracks):         # groups come before their tracks in a set
                tid, mix = f"t{track.get('Id')}", track.find("DeviceChain/Mixer")
                parent = _v(track, "TrackGroupId", "-1")
                p.add("track", id=tid, name=_v(track, "Name/EffectiveName", ""), order=float(order),
                      volume_db=_db(_f(mix, "Volume/Manual", 1.0)), pan=_f(mix, "Pan/Manual"),
                      mute=_v(mix, "Speaker/Manual", "true") != "true",
                      **({"type": kinds[track.tag]} if track.tag in kinds else {}),
                      **({"parent": f"t{parent}"} if parent != "-1" else {}))
                kind = kinds.get(track.tag, track.tag.replace("Track", "").lower())
                self.report["tracks"][kind] = self.report["tracks"].get(kind, 0) + 1
            for track in tracks:
                tid, mix = f"t{track.get('Id')}", track.find("DeviceChain/Mixer")
                self.devices(tid, track.find("DeviceChain/DeviceChain/Devices"), f"d{track.get('Id')}_")
                self.target(mix.find("Volume"), tid, "volume_db", _db)
                self.target(mix.find("Pan"), tid, "pan", float)
                for i, holder in enumerate(mix.findall("Sends/TrackSendHolder")):
                    level, sid = _db(_f(holder, "Send/Manual", 0.0)), f"s{track.get('Id')}_{i}"
                    if i >= len(returns) or returns[i] == tid:
                        continue

                    def send(sid=sid, tid=tid, to=returns[i], level=level) -> str:
                        """The send's id, making the send if it is not there yet."""
                        if sid not in p.records:
                            p.add("send", id=sid, track=tid, to=to, level_db=level)
                            self.report["sends"] += 1
                        return sid

                    if level > FADER_FLOOR_DB + 1:
                        send()
                    self.target(holder.find("Send"), send, "level_db", _db)      # an off send exists once it is automated
                for n, clip in enumerate(track.findall("DeviceChain/MainSequencer/*/ArrangerAutomation/Events/*")):
                    cid = f"c{track.get('Id')}_{n}"
                    if clip.tag == "MidiClip":
                        self.midi_clip(tid, clip, cid)
                    elif clip.tag == "AudioClip":
                        self.audio_clip(tid, clip, cid, tempo)
                self.report["not_imported"]["session_clips"] += len(track.findall("DeviceChain/MainSequencer/ClipSlotList/ClipSlot/ClipSlot/Value/*"))
            self.target(mixer.find("Volume"), "project", "master_volume_db", _db)
            self.housekeeping = {t.get("Id") for name in ("Tempo", "TimeSignature") for t in mixer.findall(f"{name}/AutomationTarget")}
            for track in [master, *tracks]:                # after every target is known
                self.envelopes(track)
        # tempo automation: a set that has it will drift from this project's single tempo
        tempo_target = mixer.find("Tempo/AutomationTarget")
        tempo_id = tempo_target.get("Id") if tempo_target is not None else None
        values = {e.get("Value") for envelope in master.findall("AutomationEnvelopes/Envelopes/AutomationEnvelope")
                  if _v(envelope, "EnvelopeTarget/PointeeId") == tempo_id for e in envelope.iter("FloatEvent")}
        self.report["not_imported"]["tempo_changes"] = len(values) > 1
        self.report.update(tempo=tempo, time_sig=p.get("project")["time_sig"], records=len(p.records))
        return self.report


def import_als(path: str | Path, directory: str | Path) -> dict:
    """Imports the set at `path` as a new project in `directory`; returns the import report."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    job = _Import(Path(path), directory)
    report = job.run()
    job.project.save(directory)
    (directory / "als_import.json").write_text(json.dumps(report, indent=1))
    return report


def expected(path: str | Path) -> dict:
    """What a set holds, counted straight from its XML without the importer: the check an import
    is held to. Notes are those of arrangement clips, as stored (before loops are unrolled)."""
    live = ET.parse(gzip.open(path)).getroot().find("LiveSet")
    master = live.find("MainTrack") if live.find("MainTrack") is not None else live.find("MasterTrack")
    tracks = list(live.find("Tracks")) + list(live.find("ReturnTracks") if live.find("ReturnTracks") is not None else [])
    clips = [c for t in tracks for c in t.findall("DeviceChain/MainSequencer/*/ArrangerAutomation/Events/*")]
    return {"tempo": float(master.find("DeviceChain/Mixer/Tempo/Manual").get("Value")),
            "names": [t.find("Name/EffectiveName").get("Value") for t in tracks],
            "groups": sum(t.tag == "GroupTrack" for t in tracks), "returns": sum(t.tag == "ReturnTrack" for t in tracks),
            "grouped": sum(t.find("TrackGroupId").get("Value") != "-1" for t in tracks),
            "midi_clips": sum(c.tag == "MidiClip" for c in clips), "audio_clips": sum(c.tag == "AudioClip" for c in clips),
            "clip_starts": sorted(round(float(c.find("CurrentStart").get("Value")), 6) for c in clips),
            "stored_notes": sum(n.get("IsEnabled", "true") == "true" for c in clips if c.tag == "MidiClip"
                                for n in c.iter("MidiNoteEvent")),
            "looped_clips": sum(c.find("Loop/LoopOn").get("Value") == "true" for c in clips),
            "devices": sum(1 for t in [master, *tracks] for _ in t.findall("DeviceChain/DeviceChain/Devices/*"))}


def check(path: str | Path, directory: str | Path) -> dict:
    """Compares an imported project with `expected(path)`: {"intact": bool, "problems": [...]}."""
    want, p = expected(path), Project.load(directory)
    tracks, clips = p.query("track"), p.query("clip")
    got = {"tempo": p.get("project")["tempo"], "names": [t["name"] for t in tracks],
           "groups": sum(t.get("type") == "group" for t in tracks), "returns": sum(t.get("type") == "return" for t in tracks),
           "grouped": sum("parent" in t for t in tracks),
           # a looped clip becomes several clips: count the ones that are not loop repeats
           "midi_clips": sum(c["type"] == "midi" for c in clips),
           "audio_clips": sum(c["type"] == "audio" and "r" not in c["id"] for c in clips),
           "clip_starts": sorted(round(c["start"], 6) for c in clips if "r" not in c["id"])}
    problems = [f"{key}: set has {str(want[key])[:60]}, project has {str(got[key])[:60]}" for key in got if got[key] != want[key]]
    notes = len(p.query("note"))
    if want["looped_clips"] == 0 and notes > want["stored_notes"]:
        problems.append(f"notes: {notes} imported from {want['stored_notes']} stored, with no loops")
    if len(p.query("device")) < want["devices"]:           # flattened racks only ever add devices
        problems.append(f"devices: set has {want['devices']} top-level devices, project has {len(p.query('device'))}")
    return {"intact": not problems, "problems": problems}


def survey(paths: List[str], out: str | Path) -> dict:
    """Imports every set in `paths` into numbered folders under `out` and checks each one."""
    out, results = Path(out), []
    for i, path in enumerate(paths):
        try:
            report = import_als(path, out / f"set_{i:03d}")
            results.append({"set": i, **check(path, out / f"set_{i:03d}"), "report": report})
        except Exception as e:  # noqa: BLE001  (a survey reports every failure, whatever it is)
            results.append({"set": i, "intact": False, "problems": [f"{type(e).__name__}: {e}"]})
        print(f"[{i + 1}/{len(paths)}] {'intact' if results[-1]['intact'] else 'PROBLEMS: ' + '; '.join(results[-1]['problems'])[:200]}",
              flush=True)
    reports = [r["report"] for r in results if "report" in r]
    total = {"sets": len(paths), "intact": sum(r["intact"] for r in results),
             "tracks": sum(sum(r["tracks"].values()) for r in reports),
             "midi_clips": sum(r["clips"]["midi"] for r in reports), "audio_clips": sum(r["clips"]["audio"] for r in reports),
             "notes": sum(r["notes"] for r in reports), "sends": sum(r["sends"] for r in reports),
             "plugin_devices": sum(r["devices"]["plugin"] for r in reports),
             "native_devices": sum(r["devices"]["native"] for r in reports),
             "placeholder_devices": sum(r["devices"]["placeholder"] for r in reports),
             "audio_clips_that_play_as_they_are": sum(r["audio_needs"]["nothing"] for r in reports),
             "audio_clips_needing_stretch": sum(r["audio_needs"]["source_bpm"] for r in reports),
             "audio_clips_needing_warp_markers": sum(r["audio_needs"]["warp_markers"] for r in reports),
             "audio_clips_transposed": sum(r["audio_needs"]["pitch"] for r in reports),
             "sets_with_tempo_changes": sum(r["not_imported"]["tempo_changes"] for r in reports),
             "missing_audio_files": sum(r["missing_audio_files"] for r in reports),
             "automation_envelopes": sum(r["automation_envelopes"] for r in reports),
             "automation_envelopes_not_imported": sum(r["not_imported"]["automation_envelopes"] for r in reports),
             "session_clips_not_imported": sum(r["not_imported"]["session_clips"] for r in reports)}
    placeholders: dict = {}
    for r in reports:
        for name, count in r["placeholders"].items():
            placeholders[name] = placeholders.get(name, 0) + count
    total["top_placeholders"] = dict(sorted(placeholders.items(), key=lambda kv: -kv[1])[:15])
    (out / "survey.json").write_text(json.dumps({"total": total, "sets": results}, indent=1))
    return total


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--survey":
        listed = [line.strip() for line in open(sys.argv[2]) if line.strip()]
        print(json.dumps(survey(listed, sys.argv[3]), indent=1))
    elif len(sys.argv) == 3:
        print(json.dumps(import_als(sys.argv[1], sys.argv[2]), indent=1))
        print(json.dumps(check(sys.argv[1], sys.argv[2]), indent=1))
    else:
        raise SystemExit(__doc__)
