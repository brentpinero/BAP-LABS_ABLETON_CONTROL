# mirror_commands.py: Remote Script commands for copying the open set and for adding to it
# without disturbing the person working in it.
#
# Runs inside Live next to __init__.py, which sends any command named in READS or WRITES here.
# Every function takes (ctx, params): ctx is the control surface (ctx._song, ctx.application(),
# ctx.show_message). They touch Live only through plain attribute access, so the tests drive
# them with stand-in objects (harness/test_mirror_commands.py).
#
#   READS    get_set_snapshot, get_user_state, get_parameter_displays, probe_api
#   WRITES   create_track, duplicate_track, insert_device, fill_track, undo, show_message, batch
#
# Writes keep the selected track and the clip shown in the detail view as they were unless
# asked not to (keep_selection: false), and `batch` wraps its commands in one undo step.

from __future__ import absolute_import, print_function, unicode_literals


def _get(obj, name, default=None):
    """An attribute of a Live object, or `default`: Live raises for properties a given
    object does not have (arm on a group track, a file path on a MIDI clip)."""
    try:
        return getattr(obj, name)
    except Exception:
        return default


def _index_in(items, wanted):
    """Where `wanted` sits in `items`, compared with == (Live hands out a new wrapper each
    time, so identity never matches); -1 if absent or None."""
    if wanted is None:
        return -1
    for i, item in enumerate(items):
        if item == wanted:
            return i
    return -1


def _track_ref(song, track):
    """A track as the rest of the Remote Script addresses it: its index, 'return:N' or 'master'."""
    i = _index_in(song.tracks, track)
    if i >= 0:
        return i
    i = _index_in(song.return_tracks, track)
    if i >= 0:
        return "return:%d" % i
    return "master" if track == song.master_track else None


# ---- reading the set ---------------------------------------------------------------------------
def _notes(clip):
    return [{"pitch": n.pitch, "start": n.start_time, "length": n.duration, "velocity": n.velocity,
             "mute": bool(_get(n, "mute", False)), "probability": _get(n, "probability", 1.0),
             "velocity_deviation": _get(n, "velocity_deviation", 0.0),
             "release_velocity": _get(n, "release_velocity", 64)}
            for n in clip.get_all_notes_extended()]


def _clip(clip, with_notes):
    out = {"name": clip.name, "start": clip.start_time, "end": clip.end_time, "length": clip.length,
           "muted": bool(_get(clip, "muted", False)), "color": _get(clip, "color"),
           "looping": bool(_get(clip, "looping", False)),
           "loop_start": _get(clip, "loop_start"), "loop_end": _get(clip, "loop_end"),
           "start_marker": _get(clip, "start_marker"), "end_marker": _get(clip, "end_marker")}
    if _get(clip, "is_midi_clip", False):
        out["type"] = "midi"
        if with_notes:
            out["notes"] = _notes(clip)
    else:
        out["type"] = "audio"
        for name in ("file_path", "gain", "pitch_coarse", "pitch_fine", "warping", "warp_mode"):
            out[name] = _get(clip, name)
    return out


def _device(device, params):
    """One device. `params`: "values" gives [[name, value]], "full" adds the range, "none" omits them."""
    parameters = list(_get(device, "parameters", ()) or ())
    out = {"name": device.name, "class_name": _get(device, "class_name"),
           "enabled": bool(parameters[0].value) if parameters else bool(_get(device, "is_active", True))}
    if params == "values":
        out["params"] = [[p.name, p.value] for p in parameters]
    elif params == "full":
        out["params"] = [{"name": p.name, "value": p.value, "min": p.min, "max": p.max,
                          "quantized": bool(_get(p, "is_quantized", False))} for p in parameters]
    if _get(device, "can_have_chains", False):
        out["chains"] = [{"name": c.name, "mute": bool(_get(c, "mute", False)),
                          "devices": [_device(d, params) for d in c.devices]}
                         for c in _get(device, "chains", ())]
    return out


def _shown(parameter):
    """A parameter's value as Live displays it ("-6.0 dB", "-inf dB"), or None."""
    return _get(parameter, "str_for_value", lambda v: None)(parameter.value)


def _mixer(track):
    # the fader and sends are positions (0..1), not levels: the text Live shows gives the dB
    mixer = track.mixer_device
    sends = list(_get(mixer, "sends", ()) or ())
    return {"volume": mixer.volume.value, "pan": mixer.panning.value, "sends": [s.value for s in sends],
            "volume_text": _shown(mixer.volume), "send_texts": [_shown(s) for s in sends]}


def _track(tracks, track, kind, params, with_clips, with_notes):
    # `tracks`: list(song.tracks), fetched once by the caller
    out = {"kind": kind, "name": track.name, "color": _get(track, "color"),
           "mute": bool(_get(track, "mute", False)), "solo": bool(_get(track, "solo", False)),
           "arm": bool(_get(track, "arm", False)), "mixer": _mixer(track),
           "devices": [_device(d, params) for d in track.devices]}
    if kind in ("regular", "group"):
        out["group"] = _index_in(tracks, _get(track, "group_track"))
        out["midi"] = bool(_get(track, "has_midi_input", False))
        out["frozen"] = bool(_get(track, "is_frozen", False))
        if kind == "group":
            out["folded"] = bool(_get(track, "fold_state", 0))
        elif with_clips:
            out["clips"] = [_clip(c, with_notes) for c in _get(track, "arrangement_clips", ()) or ()]
    return out


def set_file_path(ctx):
    """The saved set's path, or "" for a set never saved. Which object holds it differs by
    Live version, so both are tried."""
    for holder in (ctx._song, ctx.application(), _get(ctx.application(), "get_document", lambda: None)()):
        path = _get(holder, "file_path")
        if path:
            return str(path)
    return ""


def get_set_snapshot(ctx, params):
    """The whole set in one reply. `first`/`count` take a slice of the regular tracks (to read
    a large set in pieces); `params`: values | full | none; `clips`/`notes`: false to leave out."""
    song = ctx._song
    detail, with_clips = params.get("params", "values"), params.get("clips", True)
    with_notes = params.get("notes", True)
    tracks = list(song.tracks)
    first = int(params.get("first", 0))
    last = len(tracks) if params.get("count") is None else min(len(tracks), first + int(params["count"]))
    out = {"tempo": song.tempo,
           "time_sig": [song.signature_numerator, song.signature_denominator],
           "file_path": set_file_path(ctx), "track_count": len(tracks), "first": first,
           "tracks": [dict(_track(tracks, t, "group" if _get(t, "is_foldable", False) else "regular",
                                  detail, with_clips, with_notes), index=i)
                      for i, t in enumerate(tracks) if first <= i < last]}
    if first == 0:
        out["returns"] = [_track(tracks, t, "return", detail, False, False) for t in song.return_tracks]
        out["master"] = _track(tracks, song.master_track, "master", detail, False, False)
    return out


def get_user_state(ctx, params):
    """Everything a delivery must leave exactly as it found it: what is selected and shown,
    the transport, and which tracks are armed or soloed. Compared before and after."""
    song, app = ctx._song, ctx.application()
    view, shown, tracks = song.view, _get(app, "view"), list(song.tracks)
    detail = _get(view, "detail_clip")
    visible = {}
    for name in ("Session", "Arranger", "Detail", "Detail/Clip", "Detail/DeviceChain", "Browser"):
        try:
            visible[name] = bool(shown.is_view_visible(name))
        except Exception:
            pass
    return {"selected_track": _track_ref(song, _get(view, "selected_track")),
            "detail_clip": None if detail is None else {"name": detail.name, "start": _get(detail, "start_time")},
            "focused_view": _get(shown, "focused_document_view"), "visible": visible,
            "playing": bool(song.is_playing), "position": song.current_song_time,
            "record": bool(_get(song, "record_mode", False)), "loop": bool(_get(song, "loop", False)),
            "tempo": song.tempo,
            "armed": [i for i, t in enumerate(tracks) if _get(t, "arm", False)],
            "soloed": [i for i, t in enumerate(tracks) if _get(t, "solo", False)],
            "track_count": len(tracks), "can_undo": bool(_get(song, "can_undo", False))}


def get_parameter_displays(ctx, params):
    """A device's parameters with the text Live shows for them ("1.00 kHz", "-12 dB"): the
    current value, and `points` values spread over each range. Changes nothing."""
    device = ctx._resolve_track(params.get("track_index", 0)).devices[int(params.get("device_index", 0))]
    points = max(2, int(params.get("points", 9)))
    out = []
    for p in device.parameters:
        entry = {"name": p.name, "value": p.value, "min": p.min, "max": p.max,
                 "default": _get(p, "default_value"), "quantized": bool(_get(p, "is_quantized", False)),
                 "display": _get(p, "str_for_value", lambda v: None)(p.value)}
        if entry["quantized"]:
            entry["items"] = [str(i) for i in _get(p, "value_items", ()) or ()]
        else:
            values = [p.min + (p.max - p.min) * i / (points - 1.0) for i in range(points)]
            entry["points"] = [[v, p.str_for_value(v)] for v in values]
        out.append(entry)
    return {"device": device.name, "class_name": _get(device, "class_name"), "params": out}


def probe_api(ctx, params):
    """Which of the calls the mirror and the delivery want exist in this Live."""
    song, app = ctx._song, ctx.application()
    track = song.tracks[0] if len(song.tracks) else None
    version = [_get(app, name, lambda: None)() for name in ("get_major_version", "get_minor_version", "get_bugfix_version")]
    return {"live_version": ".".join(str(v) for v in version),
            "file_path": set_file_path(ctx), "song_has_file_path": hasattr(song, "file_path"),
            "app_has_file_path": hasattr(app, "file_path"),
            "undo_step": hasattr(song, "begin_undo_step") and hasattr(song, "end_undo_step"),
            "undo": hasattr(song, "undo"), "duplicate_track": hasattr(song, "duplicate_track"),
            "insert_device": track is not None and hasattr(track, "insert_device"),
            "create_midi_clip": track is not None and hasattr(track, "create_midi_clip"),
            "show_message": hasattr(ctx, "show_message")}


# ---- adding to the set -------------------------------------------------------------------------
_busy = [False]                # inside another command's undo step and selection watch


def _quietly(ctx, params, work):
    """Runs `work()` as one step of Live's undo (where Live has undo steps) and leaves the user's
    selected track, detail clip, armed tracks and playhead as they were. Live moves the selection
    to a track that got a device, and arms it, a moment AFTER the call (measured on 12.4), so the
    same tidy-up runs again on the next ticks. A new arrangement clip moves the playhead of a
    stopped set to the clip's start (measured on 12.4.17; a playing set carries on undisturbed),
    so it is put back once, straight away. Inside a batch only the batch does this."""
    if _busy[0]:
        return work()
    song = ctx._song
    view = song.view
    keep = params.get("keep_selection", True)
    step = params.get("undo_step", True) and hasattr(song, "begin_undo_step")
    before = list(song.tracks)
    track, clip = _get(view, "selected_track"), _get(view, "detail_clip")
    armed = [t for t in before if _get(t, "arm", False)]
    playhead = None if _get(song, "is_playing", False) else _get(song, "current_song_time")
    target = params.get("track_index")
    target = before[target] if isinstance(target, int) and 0 <= target < len(before) else None

    starts = [spec.get("start") for command in [{"params": params}] + list(params.get("commands", ()))
              for spec in command.get("params", {}).get("clips", ())]

    def put_back_playhead(later):
        # later: only where Live itself took it to one of the clips this command made
        if playhead is None or _get(song, "is_playing", False):
            return
        now = song.current_song_time
        if abs(now - playhead) > 1e-9 and (not later or any(abs(now - s) < 1e-6 for s in starts if s is not None)):
            song.current_song_time = playhead

    def put_back_selection(later):
        now = _get(view, "selected_track")
        ours = now not in before or now == target           # later: only undo a move this command caused
        if track is not None and now != track and (ours or not later):
            view.selected_track = track

    def put_back_clip(later):
        if clip is not None and _get(view, "detail_clip") != clip:
            view.detail_clip = clip

    def put_back_arms(later):
        for t in song.tracks:
            if _get(t, "can_be_armed", False) and _get(t, "arm", False) and t not in armed:
                t.arm = False

    def tidy(later=False):
        for step in (put_back_playhead, put_back_selection, put_back_clip, put_back_arms):
            try:                                    # each on its own: one that cannot be done (the
                step(later)                         # selected thing was deleted) must not stop the rest
            except Exception:
                pass

    _busy[0] = True
    if step:
        song.begin_undo_step()
    try:
        return work()
    finally:
        if keep:
            tidy()
        if step:
            song.end_undo_step()
        _busy[0] = False
        if keep and hasattr(ctx, "schedule_message"):
            for ticks in (1, 3):
                ctx.schedule_message(ticks, lambda: tidy(True))


def _describe(song, index):
    tracks = list(song.tracks)
    track = tracks[index]
    return {"index": index, "name": track.name, "group": _index_in(tracks, _get(track, "group_track")),
            "arm": bool(_get(track, "arm", False)), "track_count": len(tracks)}


def create_track(ctx, params):
    """A new MIDI or audio track at `index` (-1: the end), not armed. Reports the group it
    landed in (-1: none), which is how the probe learns whether an index inside a group joins it."""
    song, index = ctx._song, int(params.get("index", -1))

    def work():
        (song.create_audio_track if params.get("kind") == "audio" else song.create_midi_track)(index)
        at = len(song.tracks) - 1 if index == -1 else index
        track = song.tracks[at]
        if "name" in params:
            track.name = params["name"]
        if _get(track, "can_be_armed", False) and _get(track, "arm", False):
            track.arm = False                      # tracks made by the API come out armed
        return _describe(song, at)
    return _quietly(ctx, params, work)


def duplicate_track(ctx, params):
    """A copy of track `track_index`, placed right after it (inside the same group)."""
    song, index = ctx._song, int(params["track_index"])

    def work():
        song.duplicate_track(index)
        track = song.tracks[index + 1]
        if "name" in params:
            track.name = params["name"]
        return _describe(song, index + 1)
    return _quietly(ctx, params, work)


def insert_device(ctx, params):
    """One of Live's own devices by name ("EQ Eight") at `index` in a track's chain (Live 12.3+)."""
    track = ctx._resolve_track(params.get("track_index", 0))
    index = int(params.get("index", len(track.devices)))

    def work():
        try:
            track.insert_device(params["name"], index)
        except TypeError:
            track.insert_device(params["name"])
        return {"devices": [d.name for d in track.devices]}
    return _quietly(ctx, params, work)


def _library_item(browser, path, name):
    """A file of the User Library by its folder path ("Presets/Audio Effects/Recs sounds") and
    name, walking only that path, not the whole browser."""
    node = browser.user_library
    for part in [p for p in path.split("/") if p and p != "user_library"] + [name]:
        found = None
        for child in node.children:
            if child.name == part or child.name.rsplit(".", 1)[0] == part:
                found = child
                break
        if found is None:
            raise ValueError("the User Library has no %r under %r" % (part, path))
        node = found
    return node


def load_preset(ctx, params):
    """A preset file of the User Library ({"path": its folder, "name"}) onto a track, at the end
    of its chain. Live only loads onto the selected track, so the selection is moved there for
    the call and put back, like every other write here."""
    track = ctx._resolve_track(params.get("track_index", 0))

    def work():
        browser = ctx.application().browser
        item = _library_item(browser, params["path"], params["name"])
        ctx._song.view.selected_track = track
        browser.load_item(item)
        return {"item": item.name, "devices": [d.name for d in track.devices]}
    return _quietly(ctx, params, work)


def fill_track(ctx, params):
    """Sets up a track in one go: name, colour, mute, level, pan, and MIDI clips with their
    notes ([{start, length, name, notes: [{pitch, start, length, velocity}]}])."""
    track = ctx._resolve_track(params.get("track_index", 0))

    def work():
        for name in ("name", "color_index", "mute"):
            if name in params:
                setattr(track, name, params[name])
        if "volume" in params:
            track.mixer_device.volume.value = max(0.0, min(1.0, params["volume"]))
        if "pan" in params:
            track.mixer_device.panning.value = max(-1.0, min(1.0, params["pan"]))
        notes = 0
        for spec in params.get("clips", ()):
            track.create_midi_clip(spec["start"], spec["length"])
            clip = next((c for c in track.arrangement_clips if abs(c.start_time - spec["start"]) < 0.01), None)
            if clip is None:
                raise RuntimeError("Live made no clip at beat %s" % spec["start"])
            if "name" in spec:
                clip.name = spec["name"]
            if spec.get("notes"):
                from Live import Clip as LiveClip
                clip.add_new_notes(tuple(LiveClip.MidiNoteSpecification(
                    pitch=int(n["pitch"]), start_time=float(n["start"]), duration=float(n["length"]),
                    velocity=float(n.get("velocity", 100)), mute=bool(n.get("mute", False)))
                    for n in spec["notes"]))
                notes += len(spec["notes"])
        return {"name": track.name, "clips": len(params.get("clips", ())), "notes": notes}
    return _quietly(ctx, params, work)


def undo(ctx, params):
    """One step of Live's undo: how the probe counts the steps a delivery left behind."""
    ctx._song.undo()
    return {"track_count": len(ctx._song.tracks), "can_undo": bool(_get(ctx._song, "can_undo", False))}


def show_message(ctx, params):
    """A line of text in Live's status bar."""
    ctx.show_message(str(params.get("text", "")))
    return {"shown": True}


def batch(ctx, params):
    """Several of these commands in one go and, where Live allows, one undo step.
    {"commands": [{"type", "params"}]}; stops at the first failure and says which."""
    def work():
        results = []
        for n, command in enumerate(params.get("commands", ())):
            handler = WRITES.get(command.get("type")) or READS.get(command.get("type"))
            if handler is None or handler in (batch, undo):
                raise ValueError("command %d: %r cannot run in a batch" % (n, command.get("type")))
            try:
                results.append(handler(ctx, command.get("params", {})))
            except Exception as e:
                raise RuntimeError("command %d (%s): %s" % (n, command.get("type"), e or type(e).__name__))
        return results
    step = params.get("undo_step", True) and hasattr(ctx._song, "begin_undo_step")
    return {"results": _quietly(ctx, params, work), "undo_step": bool(step)}


READS = {"get_set_snapshot": get_set_snapshot, "get_user_state": get_user_state,
         "get_parameter_displays": get_parameter_displays, "probe_api": probe_api}
WRITES = {"create_track": create_track, "duplicate_track": duplicate_track, "insert_device": insert_device,
          "fill_track": fill_track, "load_preset": load_preset, "undo": undo, "show_message": show_message, "batch": batch}
