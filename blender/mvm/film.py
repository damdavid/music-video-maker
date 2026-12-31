"""The realistic renderer: builds one song section at a time as a small film scene - real places, lifelike people, recorded motion.

Sections are built and rendered separately (render.py joins them), so each can have its own place and light. Everything is keyed
at the song's own frame numbers. Falls to scene.py's simpler drawn world when the realism pack is not installed.
"""

import math
import random
import zlib

import bpy
import numpy as np
from mathutils import Vector

from . import assets, clips, contact, direct, filmplan, grade as grading, lyrics as lyric_text, mocap, perform, place as places, rules, visemes, wear, weather as precipitation, world
from .body import HEIGHT, infer_gender
from .human import MOODS, Human, _Curves, expression, uneven
from .scene import BY_ACTION, DEFAULT_COLORS, _fallback_scene, materials_rgb, smoothed
from .timing import beat_period, beat_phase, eye_open, hash_noise, line_words, section_spans, title_close_window, title_window, video_size

SPOT = {"left": -0.95, "center": 0.0, "right": 0.95}
MAX_CROWD = 8
MAX_SATURATION = 1.18  # "vivid" was made for drawings; much more than this and real skin turns orange
# Lighting styles: amounts are relative to the light already in the place. `side` is how far round from the camera the key light stands.
LIGHTING = {
    "natural": dict(key=0.4, rim=0.45, side=42, key_color=(1.0, 0.96, 0.9), rim_color=(1.0, 0.97, 0.92), lift=1.0),
    "golden": dict(key=0.4, rim=1.5, side=50, key_color=(1.0, 0.82, 0.6), rim_color=(1.0, 0.62, 0.3), lift=0.92),
    "moody": dict(key=0.95, rim=0.7, side=78, key_color=(1.0, 0.92, 0.82), rim_color=(0.7, 0.82, 1.0), lift=0.45),
    "silhouette": dict(key=0.0, rim=1.1, side=40, key_color=(1.0, 1.0, 1.0), rim_color=(1.0, 0.95, 0.88), lift=1.0, dark=0.86),
    "neon": dict(key=0.9, rim=2.6, side=62, key_color=(1.0, 0.16, 0.62), rim_color=(0.12, 0.62, 1.0), lift=0.5),
    "stage": dict(key=1.6, rim=2.6, side=30, key_color=(1.0, 0.93, 0.84), rim_color=(0.62, 0.74, 1.0), lift=0.42),
}
CROWD_TOPS = ("#4b5563", "#6b4f3a", "#374151", "#7c2d2d", "#475e52", "#8b8378", "#1f2937", "#5b4a6b")
CROWD_SKIN = ("#e3b28e", "#c98f68", "#8d5a3b", "#5b3a28", "#efc8a8")
# The colours of the people behind, by the range chosen for the scene: their clothes, and their belts, sashes and ties.
CROWD_COLORS = {
    "muted": (CROWD_TOPS, ("#8b8378", "#6b4f3a", "#4b5563")),
    "earthy": (("#7a5a3c", "#8c6f4e", "#6b4a2f", "#a08660", "#5e5136", "#85532f"), ("#4a3423", "#9c7a4a", "#6e2f22")),
    "dark": (("#1c1e24", "#26221f", "#1b2430", "#2b1d22", "#20291f", "#17171a"), ("#3a3a40", "#4a3423", "#2c3444")),
    "pale": (("#e4ddcf", "#d3c8b4", "#ece8e0", "#c9cfd2", "#dccfbd", "#cdbfa6"), ("#a58d68", "#8d9aa3", "#b59f86")),
    "warm": (("#8c2f22", "#b0602a", "#a87a2c", "#7d2a35", "#9c4a34", "#c08a4a"), ("#d0a050", "#5a1f1c", "#e0c79a")),
    "cool": (("#27466b", "#2f6470", "#41557f", "#2f5a4c", "#5a5b86", "#6c8aa0"), ("#a9bcc8", "#1f2f47", "#7f9a94")),
    "bright": (("#c8322b", "#e0a21c", "#1f74b8", "#2c9a5b", "#c2407f", "#e06a25"), ("#f0e6d0", "#20304f", "#e8c23a")),
}
PROP_MODELS = {"lamp": "street_lamp_01", "tree": "tree_small_02", "suitcase": "vintage_suitcase", "campfire": "stone_fire_pit"}
CHAIR = "painted_wooden_chair_01"
STOOL = "wooden_stool_01"


def pan(frm: np.ndarray, to: np.ndarray) -> np.ndarray:
    """Camera rotations (XYZ euler) for looking from one point to another, per frame, without jumps by a whole turn."""
    e = np.array([Vector(d).to_track_quat("-Z", "Y").to_euler("XYZ") for d in to - frm])
    return np.unwrap(e, axis=0)


def cast_member(name: str, ch: dict, worn: dict | None = None, seated: bool = False) -> Human:
    """A person of the cast, in what they wear in this scene. What was left to natural variation follows from their id, so it never changes."""
    worn = worn or {}
    hair, outfit = ch.get("hair") or "short", worn.get("outfit") or ch.get("outfit") or "tee"
    gender = ch.get("gender") or infer_gender(hair, ch.get("outfit") or "tee")
    hat = ch.get("hat") if worn.get("hat") is None else (None if worn["hat"] == "none" else worn["hat"])
    accessories = ch.get("accessories") or [] if worn.get("accessories") is None else worn["accessories"]
    return Human(
        name, ch.get("colors") or DEFAULT_COLORS, hair, outfit, gender, HEIGHT[gender] * (ch.get("build") or 1.0), hat=hat, accessories=accessories,
        age=ch.get("age") or "young", seed=zlib.crc32(ch["id"].encode()), face=ch.get("face"), seated=seated, weight=ch.get("weight"), muscle=ch.get("muscle"),
        ancestry=ch.get("ancestry"), eye_color=ch.get("eye_color"), freckles=ch.get("freckles"), makeup=ch.get("makeup"), facial_hair=ch.get("facial_hair"),
    )


class Film:
    def __init__(self, props: dict, seconds: float | None):
        self.props = props
        self.analysis, self.settings = props["analysis"], props.get("settings") or {}
        self.fps = int(self.settings.get("fps") or 30)
        self.duration = min(seconds, self.analysis["duration"]) if seconds else self.analysis["duration"]
        self.n_frames = max(1, int(round(self.duration * self.fps)))
        self.seed = zlib.crc32(f"{(props.get('meta') or {}).get('title', '')}|{self.analysis['duration']}".encode()) % 1_000_003
        self.size = video_size(self.settings)
        board = props.get("storyboard") or {}
        self.cast = {c["id"]: c for c in board.get("cast") or []} or {"lead": {"id": "lead", "colors": DEFAULT_COLORS}}
        self.scenes = {s["section_ref"]: s for s in board.get("scenes") or []}
        self.moods, self.cues = board.get("moods") or [], board.get("cues") or []
        self.plan = props.get("plan") or {}
        self.styles = {s["section_ref"]: s for s in self.plan.get("sections") or []}
        self.lines = (props.get("lyrics") or {}).get("lines") or []
        self.beats, self.downbeats = self.analysis.get("beats") or [], self.analysis.get("downbeats") or []
        self.beat_len = beat_period(self.analysis)
        self.parts = []  # (section, first frame, last frame + 1)
        for i, (a, b) in enumerate(section_spans(self.analysis)):
            f0, f1 = int(a * self.fps), min(int(b * self.fps), self.n_frames)
            if f1 > f0:
                self.parts.append((i, f0, f1))
        if self.parts:  # rounding must not lose the last frames
            i, f0, _ = self.parts[-1]
            self.parts[-1] = (i, f0, self.n_frames)

    def scene_for(self, i: int) -> dict:
        if not self.scenes:
            return _fallback_scene(list(self.cast.values()))
        return self.scenes.get(i) or self.scenes[max((k for k in self.scenes if k <= i), default=min(self.scenes))]

    # ------------------------------------------------------------------ one section

    def build(self, part: int, emit=lambda p: None, only: int | None = None) -> None:
        """Clears Blender and builds one section, or just the shot around one frame."""
        i, f0, f1 = self.parts[part]
        spec = self.scene_for(i)
        seed = self.seed + 101 * i
        rng = random.Random(seed)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        self.scene = scene
        scene.render.fps = self.fps
        scene.render.resolution_x, scene.render.resolution_y = self.size
        scene.frame_start, scene.frame_end = f0, f1 - 1
        self.words = bpy.data.scenes.new("words")
        self.words["mvm_tint"] = [1.0, 1.0, 1.0, 0.0]
        a, b = f0 / self.fps, f1 / self.fps
        intensity = (self.styles.get(i) or {}).get("intensity", 0.5)
        members = [c for c in spec.get("characters") or [] if c["character_id"] in self.cast]
        action = members[0].get("action", "idle") if members else "idle"
        shots = filmplan.cut(a, b, spec.get("shots") or [], self.downbeats, self.beat_len * 4, intensity, action, seed, self.settings.get("auto_cuts", True))
        if only is not None:  # a still needs a second or two around it, not the whole section
            f0, f1 = max(f0, only - self.fps), min(f1, only + self.fps // 2)
        self.f = np.arange(f0, f1)
        self.t = self.f / self.fps
        t = self.t
        rms, rate = self.analysis.get("rms") or [], self.analysis.get("fps") or 30
        onset = self.analysis.get("onset_strength") or []
        self.energy = np.array([smoothed(rms, rate, x) for x in t])
        self.beat = np.array([beat_phase(self.beats, x, self.analysis.get("bpm") or 120) for x in t])
        pulse = np.array([rules.beat_envelope(self.beats, x) for x in t])
        cue_states = [rules.cues_at(self.cues, x) for x in t]
        emit(0.05)

        style = LIGHTING.get(spec.get("lighting") or "natural", LIGHTING["natural"])
        location = filmplan.pick_location(spec, seed)
        tod, weather = spec.get("time_of_day") or location["time"], spec.get("weather") or "clear"
        cast = self._people(members, spec, a, b, seed, location, rng)
        emit(0.35)
        crowd_n = min(MAX_CROWD, rules.crowd_size(spec.get("crowd"), intensity, action, self.settings.get("crowds", True)))
        self._perform(cast, cue_states, a, seed)
        cam = self._camera(cast, shots, seed)
        self._gaze_and_key(cast, cam, cue_states, a, seed)
        emit(0.6)
        view = cam["yaw"]
        self.place = places.Place(scene, location, tod, weather, view, style["lift"], style.get("dark", 0.0))
        for frame, x, y in cam["stands"]:
            self.place.stand_at(frame, x, y)
        self._crowd(crowd_n, spec, cast, action, intensity, location, a, seed, rng, cam)
        emit(0.8)
        self._furnish(spec, cast, location, rng)
        self._lights(style, cam, pulse)
        falls = precipitation.build(weather, (0.0, 0.0, 0.0), self.cam, seed, light=self.place.level * (1.6 if weather == "rain" else 1.1)) if weather in ("rain", "snow") and location["setting"] != "room" else []
        has_words = self._text(f0, f1)
        finish = self.plan.get("global") or {"grain": 0.2, "vignette": 0.25}
        self.grade = g = grading.Grade(scene, film=True, words=self.words if has_words else None, white=self.place.white, grain=finish.get("grain") or 0.0, vignette=finish.get("vignette") or 0.0)
        kind = (self.styles.get(i) or {}).get("grade") or "none"
        symbols = {n: wear.SymbolRig(n) for n in {c["symbol"][0] for c in cue_states if c["symbol"]}}
        for k, f in enumerate(self.f):
            f, x = int(f), float(t[k])
            look = rules.blend_grades(kind, kind, 1.0, rules.grade_strength(self.energy[k]))
            g.key(f, look | {"saturate": min(MAX_SATURATION, look["saturate"])}, 0.0)
            tint = rules.cue_tint(cue_states[k])
            self.words["mvm_tint"] = [*materials_rgb(tint[0]), tint[1]] if tint else [1.0, 1.0, 1.0, 0.0]
            self.words.keyframe_insert('["mvm_tint"]', frame=f)
            if falls:
                precipitation.key_amount(falls, rules.weather_mood(self.energy[k], smoothed(onset, rate, x)), f)
            for name, rig in symbols.items():
                state = cue_states[k]["symbol"]
                if state and state[0] == name and cast:
                    self._symbol(rig, f, k, cast[0], cam, state[1])
                else:
                    rig.hide(f)
        emit(1.0)

    # ------------------------------------------------------------------ people and where they stand

    def _people(self, members: list[dict], spec: dict, a: float, b: float, seed: int, location: dict, rng) -> list[dict]:
        pairs = contact.pairings(members)
        spots = [SPOT[c.get("placement") or "center"] for c in members]
        if len(members) == 1:
            spots = [0.0]
        for k in range(1, len(spots)):  # nobody stands in the same place
            while any(abs(spots[k] - s) < 0.7 for s in spots[:k]):
                spots[k] += 0.8 if spots[k] >= 0 else -0.8
        where = {c["character_id"]: s for c, s in zip(members, spots)}
        out = []
        for j, c in enumerate(members):
            ch = self.cast[c["character_id"]]
            worn = c.get("wear") or {}
            who = cast_member(f"p{j}", ch, worn, c.get("action") == "sit")
            action = c.get("action", "idle")
            sign = 1.0 if (c.get("facing") or "right") == "right" else -1.0
            target = c.get("looks_at")
            pair = pairs[j]
            if pair and pair.kind in contact.FACE_TO_FACE:
                yaw = 90.0 * pair.sign
            elif action in filmplan.MOVERS:
                yaw = 90.0 * sign
            elif target in where and target != c["character_id"]:
                yaw = 62.0 * (1 if where[target] > where[c["character_id"]] else -1)
            elif target == "camera":
                yaw = 8.0 * sign
            else:
                yaw = 28.0 * sign
            out.append(dict(who=who, c=c, j=j, action=action, yaw=math.radians(yaw), x=spots[j], y=0.35 * j, pair=pair, h=who.h))
        for o in out:  # touching people stand together: face to face, or side by side facing the same way
            pair = o["pair"]
            if pair and pair.role == "a":
                other = out[pair.partner]
                gap = contact.GAP[pair.kind] * (0.95 if pair.kind == "hug" else 1.0) * (o["h"] + other["h"]) / 2
                if pair.kind in contact.FACE_TO_FACE:
                    o["x"], other["x"], o["y"], other["y"] = -gap / 2 * pair.sign, gap / 2 * pair.sign, 0.0, 0.0
                else:
                    other["yaw"], other["action"] = o["yaw"], o["action"]
                    ax, ay = math.cos(o["yaw"]), math.sin(o["yaw"])  # to their left
                    m = o["x"]
                    o["x"], o["y"], other["x"], other["y"] = m - ax * gap / 2, -ay * gap / 2, m + ax * gap / 2, ay * gap / 2
        sitters = [o for o in out if o["action"] == "sit" and not o["pair"]]
        self.seat = None
        if sitters:
            soft = location["setting"] in ("field", "shore", "forest") and "bench" not in (spec.get("props") or [])
            self.seat = "ground" if soft else "chair" if location["setting"] == "room" else "bench" if location["setting"] in ("city", "road") or "bench" in (spec.get("props") or []) else "stool"
            if self.seat == "bench":
                for n, o in enumerate(sitters):
                    o["yaw"] = sitters[0]["yaw"] * 0.6
                    away = (n - (len(sitters) - 1) / 2) * 0.62
                    o["x"], o["y"] = away * math.cos(o["yaw"]), away * math.sin(o["yaw"])
        return out

    def _perform(self, cast: list[dict], cues: list[dict], a: float, seed: int) -> None:
        t = self.t
        n = len(t)
        mid_t = (self.f[0] + self.f[-1]) / 2 / self.fps - a
        lead_speed = None
        for o in cast:
            who, c, action = o["who"], o["c"], o["action"]
            sk, H = who.sk, who.h
            phase = (seed * 0.37 + o["j"] * 1.9) % 6.0
            take = "sit_ground" if action == "sit" and self.seat == "ground" else clips.take_for(action, c.get("manner"), seed + o["j"])
            clip = mocap.load(assets.MOTION / f"{take}.npz")
            since = t - a
            p = perform.play(clip, sk, since, clips.CLIPS[take][3], action, self.beat_len, offset=phase, speed=lead_speed if action in filmplan.MOVERS else None)
            if take == "sit_ground":
                perform.sit_down(p, sk, H)
            perform.clear_hips(p, sk, who.arms_out)
            place = np.zeros((n, 3))
            place[:, 0], place[:, 1] = o["x"], o["y"]
            if action in filmplan.MOVERS:
                if lead_speed is None:
                    lead_speed = perform.pace(p, since[-1] - since[0])
                # They pass the middle of the set in the middle of the scene.
                along = np.array([math.sin(o["yaw"]), -math.cos(o["yaw"]), 0.0]) * lead_speed
                place -= along * mid_t
                p.hips[:, :2] += np.array([0.0, -1.0]) * (lead_speed * since[0] - 0.0)
            direct.gesture(p, sk, H, action, t, since if n > 2 * self.fps else since + 9, self.energy, phase)
            if action in ("idle", "sit", "lean", "cross_arms", "slump"):
                direct.nod(p, sk, self.beat, self.energy, 0.07)
            for side in ("Left", "Right"):
                perform.curl(p, sk, side, 0.22 if action != "slump" else 0.3)
            # What they carry: the scene's item, or for the lead what a lyric line hands them.
            holding = [c.get("holding")] * n
            if o["j"] == 0:
                holding = [s["holding"] or h for s, h in zip(cues, holding)]
            for kind in {h for h in holding if h}:
                who.add_held(kind, self.cast[c["character_id"]].get("colors") or DEFAULT_COLORS)
                held = perform.smooth(np.array([1.0 if h == kind else 0.0 for h in holding]), 7)
                rig = who.held[kind]
                guitar = None
                if kind == "guitar":
                    at = np.array(who.spine_rest)
                    guitar = (at + np.array(rig.neck), at + np.array(rig.strings))
                direct.carry(p, sk, H, kind, held, t, self.beat, self.energy, guitar, who.grasp.get(kind))
            o.update(p=p, sk=sk, place=place, yaws=np.full(n, o["yaw"]), holding=holding, phase=phase)
        for o in cast:
            if o["pair"] and o["pair"].role == "a":
                other = cast[o["pair"].partner]
                ends = [dict(p=q["p"], sk=q["sk"], h=q["h"], yaw=q["yaws"], place=q["place"]) for q in (o, other)]
                direct.touch(o["pair"].kind, *ends)
        for o in cast:
            joints = direct.to_world(o["p"].joints(o["sk"])[:, 0], o["yaws"], o["place"])
            head = direct.to_world(o["p"].joints(o["sk"])[:, o["sk"].index("Head")], o["yaws"], o["place"])
            o["hips"], o["head"] = joints, head + np.array([0, 0, 0.075 * o["h"]])

    def _gaze_and_key(self, cast: list[dict], cam: dict, cues: list[dict], a: float, seed: int) -> None:
        t, n = self.t, len(self.t)
        for o in cast:
            c, who, sk, j = o["c"], o["who"], o["sk"], o["j"]
            target = None
            others = {q["c"]["character_id"]: q for q in cast if q is not o}
            strength = 0.85
            if c.get("looks_at") in others:
                target = others[c["looks_at"]]["head"]
            elif o["pair"] and o["pair"].kind != "hug":
                target, strength = cast[o["pair"].partner]["head"], 0.5 if o["pair"].kind == "hold_hands" else 0.8
            elif c.get("looks_at") == "camera":
                target = cam["pos"]
            elif o["action"] == "look_up":
                target = o["head"] + np.array([math.sin(o["yaw"]) * 3, -math.cos(o["yaw"]) * 3, 2.4])
            elif o["action"] == "slump":
                target, strength = o["hips"] + np.array([math.sin(o["yaw"]) * 0.9, -math.cos(o["yaw"]) * 0.9, -0.6]), 0.6
            elif o["action"] in ("idle", "sit", "lean", "cross_arms", "reach", "point"):
                # Somewhere off past the camera, drifting to a new spot now and then.
                off = np.stack([np.sin(np.floor(t / 4.5 + o["phase"]) * 1.7) * 1.3, 0 * t], 1)
                off = perform.smooth(off, 12)[:, 0]
                target = o["head"] + np.stack([np.sin(o["yaw"] + off * 0.35) * 4, -np.cos(o["yaw"] + off * 0.35) * 4, -0.15 + 0 * t], 1)
                strength = 0.7
            own = None if target is None else direct.to_own(target, o["yaws"], o["place"])
            if own is not None and c.get("looks_at") == "camera":  # nobody turns their head right round after the camera
                seen = np.abs(np.arctan2(own[:, 0] - o["p"].hips[:, 0], -(own[:, 1] - o["p"].hips[:, 1]))) < 1.4
                ahead = o["p"].hips + np.array([0.0, -4.0, 0.6 * o["h"]])
                own = np.where(seen[:, None], own, ahead)
            eyes = direct.gaze(o["p"], sk, own, o["action"], t, o["phase"], strength)
            direct.settle(o["p"], sk)
            names = [m for m in MOODS]
            default = c.get("expression") or ("happy" if o["pair"] else None) or BY_ACTION.get(o["action"], "neutral")
            mood = np.zeros((n, len(names)))
            for k, x in enumerate(t):
                m = (rules.mood_at(self.moods, x) if j == 0 else None) or default
                mood[k, names.index(m if m in names else "neutral")] = 1.0
            mood = perform.smooth(mood, 8)
            blink = np.array([eye_open(x, j) for x in t])
            # The recorded blink stops at 0.15 open; close the lids fully.
            blink = np.clip((blink - 0.15) / 0.85, 0, 1)
            lips = None
            if j == 0 and self.lines:  # the lead sings; louder passages open the mouth further
                lips = visemes.track([w for line in self.lines for w in line_words(line)], t, self.fps)
                lips["mouth-open"] = np.clip(lips["mouth-open"] * (0.75 + 0.45 * np.clip(self.energy, 0, 1)), 0, 1)
            strength = np.array([rules.expression_strength(e) for e in self.energy])
            face = expression(mood, names, np.clip(strength, 0, 1.15) * 0.85, blink, lips)
            face = uneven(face, t, zlib.crc32(c["character_id"].encode()) % 1000, down=-eyes[:, 1])
            who.animate(int(self.f[0]), o["p"], eyes, face, o["place"], o["yaws"])
            for k, f in enumerate(self.f):
                who.hold(int(f), o["holding"][k])

    def _crowd(self, count: int, spec: dict, cast: list[dict], action: str, intensity: float, location: dict, a: float, seed: int, rng, cam: dict) -> None:
        if not count:
            return
        moving = action in filmplan.MOVERS
        span = np.ptp(cast[0]["place"][:, 0] + cast[0]["p"].hips[:, 1] * 0) if cast else 0.0
        reach = (abs(cast[0]["hips"][-1, 0] - cast[0]["hips"][0, 0]) / 2 if moving and cast else 0.0) + span
        deep = (1.9, 4.2) if location["setting"] == "room" else (2.2, 6.5)
        # What the scene asks of them; its own dice, so a scene that asks for nothing looks as it always did.
        worn, asked, attention = spec.get("crowd_outfits") or [], spec.get("crowd_action"), spec.get("crowd_attention")
        look = random.Random(seed + 31)
        colours = CROWD_COLORS.get(spec.get("crowd_colors") or "")
        order = look.sample(worn, len(worn))
        n_t = len(self.t)
        people = []
        for n in range(count):
            gender = "female" if rng.random() < 0.5 else "male"
            colors = dict(body=rng.choice(CROWD_SKIN), hair=rng.choice(("#1d1512", "#3b2618", "#6b4a2c", "#8a8580")), top=rng.choice(CROWD_TOPS), bottom=rng.choice(("#22262f", "#2f3a52", "#3a332c")), accent="#c8c0b0")
            hair, outfit = rng.choice(("short", "long", "bun") if gender == "female" else ("short",)), rng.choice(("tee", "hoodie", "jacket", "tee"))
            height, age = rng.uniform(0.95, 1.04), rng.choice(("young", "young", "middle", "old"))
            hat = None
            if colours:
                colors["top"], colors["accent"] = look.choice(colours[0]), look.choice(colours[1])
            if order:
                outfit = order[n % len(order)]  # an even mix, however few they are
                if outfit in ("dress", "skirt") and gender == "male":
                    gender, hair = "female", look.choice(("long", "bun"))
                if outfit == "armor":
                    hat = "helmet"
                    hair = "short"
                    colors["accent"], colors["bottom"] = look.choice(("#8a5a30", "#7d5a3a", "#94703f")), look.choice(("#3a2519", "#4a3021", "#2c2019"))
                    if not colours:
                        colors["top"] = look.choice(("#6e2a24", "#7a3b2a", "#5f2f2b"))
                if outfit.startswith("BoM-"):  # as in their pictures: a lighter robe beneath, a coloured edge, and heads mostly covered
                    colors["bottom"], colors["accent"] = look.choice(("#e6dcc8", "#c9b48a", "#a9674a", "#8d8455")), look.choice(("#2f6f7c", "#b98a35", "#7a2f2a", "#3d5a7a"))
                    if not colours:
                        colors["top"] = look.choice(("#8d8455", "#a05a3c", "#6f5a7c", "#4d6a5a", "#b08a55", "#3f5f78"))
                    covered = outfit not in ("BoM-tunic", "BoM-jerkin", "BoM-vest")
                    hat = "BoM-headscarf" if covered and look.random() < 0.75 else "BoM-headband" if not covered and look.random() < 0.5 else None
            who = Human(f"x{n}", colors, hair, outfit, gender, HEIGHT[gender] * height, hat=hat, age=age, seed=seed + 31 * n, detail=0, seated=asked == "sit")
            does = rules.crowd_action(intensity, rng.random(), False)
            if moving:
                does = "walk" if rng.random() < 0.7 else "idle"
            does = asked or does
            people.append(self._behind(n, count, who, does, attention, cast, moving, reach, deep, location, a, seed, rng, look, people))
        middle = cast[0]["head"] if cast else np.tile([0.0, 0.0, 1.6], (n_t, 1))
        for n, o in enumerate(people):
            target = None
            if attention == "lead":
                target = middle
            elif attention == "camera":
                target = cam["pos"]
            elif attention == "own" and o["does"] not in filmplan.MOVERS:
                near = min((q for q in people if q is not o), key=lambda q: np.hypot(q["x"] - o["x"], q["y"] - o["y"]), default=None)
                if near is not None and n % 3 != 2 and near["does"] not in filmplan.MOVERS and np.hypot(near["x"] - o["x"], near["y"] - o["y"]) < 2.6:
                    target = near["head"]
                else:  # lost in thought
                    target = o["head"] + np.array([math.sin(o["yaw"]) * 2, -math.cos(o["yaw"]) * 2, -0.7])
            p, who, yaws = o["p"], o["who"], np.full(n_t, o["yaw"])
            eyes = np.zeros((n_t, 2))
            if target is not None:
                own = direct.to_own(np.asarray(target), yaws, o["place"])
                seen = np.abs(np.arctan2(own[:, 0] - p.hips[:, 0], -(own[:, 1] - p.hips[:, 1]))) < 1.5
                own = np.where(seen[:, None], own, p.hips + np.array([0.0, -4.0, 0.6 * who.h]))
                eyes = direct.gaze(p, who.sk, own, o["does"], self.t, 1.7 * n, 0.85)
            direct.settle(p, who.sk)
            who.animate(int(self.f[0]), p, eyes, {}, o["place"], yaws)
        self._crowd_seats(people, location)

    def _behind(self, n: int, count: int, who, does: str, attention: str | None, cast: list[dict], moving: bool, reach: float, deep: tuple, location: dict, a: float, seed: int, rng, look, people: list[dict]) -> dict:
        """One of the people behind: how they move, where they are and which way they face."""
        soft = location["setting"] in ("field", "shore", "forest")
        take = "sit_ground" if does == "sit" and soft else clips.take_for(does, None, seed + 7 * n)
        clip = mocap.load(assets.MOTION / f"{take}.npz")
        since = self.t - a
        phase = rng.uniform(0, 6)
        p = perform.play(clip, who.sk, since, clips.CLIPS[take][3], does, self.beat_len, offset=phase)
        if take == "sit_ground":
            perform.sit_down(p, who.sk, who.h)
        perform.clear_hips(p, who.sk, who.arms_out)
        x = -(3.4 + reach) + 2 * (3.4 + reach) * (n + rng.uniform(0.2, 0.8)) / count
        y = rng.uniform(*deep)
        sign = rng.choice((-1, 1))
        place = np.zeros((len(self.t), 3))
        lead = cast[0]["hips"].mean(0) if cast else np.zeros(3)
        if does in filmplan.MOVERS:
            if attention == "lead" and moving:  # they go along with the lead
                sign = 1 if cast[0]["hips"][-1, 0] >= cast[0]["hips"][0, 0] else -1
            yaw = math.radians(90 * sign)
            speed = perform.pace(p, since[-1] - since[0])
            place[:, 0] -= sign * speed * (since[0] + since[-1]) / 2
            p.hips[:, 1] -= speed * since[0]
        else:
            yaw = math.atan2(-x, y) * 0.8 + rng.uniform(-0.4, 0.4)
            if attention == "lead":
                yaw = math.atan2(lead[0] - x, y - lead[1]) + look.uniform(-0.25, 0.25)
            elif attention == "own":
                yaw = look.uniform(-math.pi, math.pi) if does != "sit" else yaw + look.uniform(-0.6, 0.6)
                near = min(people, key=lambda q: np.hypot(q["x"] - x, q["y"] - y), default=None)
                if n % 3 == 1 and near is not None and near["does"] not in filmplan.MOVERS and does != "sit":  # two of them talk together
                    x, y = near["x"] + look.choice((-1, 1)) * look.uniform(0.8, 1.0), near["y"] + look.uniform(-0.3, 0.3)
                    yaw = math.atan2(near["x"] - x, y - near["y"])
                    near["yaw"] = math.atan2(x - near["x"], near["y"] - y) + look.uniform(-0.3, 0.3)
        if does == "sit" and location["setting"] in ("city", "road") and n % 2 and people:  # two to a bench
            yaw = people[-1]["yaw"]
            x, y = people[-1]["x"] + 0.62 * math.cos(yaw), people[-1]["y"] + 0.62 * math.sin(yaw)
        place[:, 0] += x
        place[:, 1] += y
        direct.gesture(p, who.sk, who.h, does, self.t, since if len(self.t) > 2 * self.fps else since + 9, self.energy, phase)
        for side in ("Left", "Right"):
            perform.curl(p, who.sk, side, 0.25)
        yaws = np.full(len(self.t), yaw)
        joints = p.joints(who.sk)
        return dict(who=who, does=does, p=p, sk=who.sk, h=who.h, x=x, y=y, yaw=yaw, place=place, soft=soft,
                    hips=direct.to_world(joints[:, 0], yaws, place), head=direct.to_world(joints[:, who.sk.index("Head")], yaws, place) + np.array([0, 0, 0.075 * who.h]))

    def _crowd_seats(self, people: list[dict], location: dict) -> None:
        sitters = [o for o in people if o["does"] == "sit" and not o["soft"]]
        if location["setting"] in ("city", "road"):
            for k in range(0, len(sitters), 2):
                self._seat(None, sitters[k : k + 2])
        else:
            for o in sitters:
                self._seat(CHAIR if location["setting"] == "room" else STOOL, [o])

    # ------------------------------------------------------------------ camera

    def _camera(self, cast: list[dict], shots: list, seed: int) -> dict:
        t, n = self.t, len(self.t)
        data = bpy.data.cameras.new("cam")
        self.cam = bpy.data.objects.new("cam", data)
        self.scene.collection.objects.link(self.cam)
        self.scene.camera = self.cam
        data.dof.use_dof = True
        data.clip_start, data.clip_end = 0.05, 2000
        data.dof.aperture_blades = 7
        aspect = self.size[0] / self.size[1]
        rng = random.Random(seed + 5)
        pos, aim = np.zeros((n, 3)), np.zeros((n, 3))
        lens, focus, fstop, subject = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros((n, 3))
        ids = {o["c"]["character_id"]: o for o in cast}
        cuts, stands, yaw0 = [], [], None
        cams = []
        for shot in shots:
            pick, pick2 = rng.random(), rng.random()
            sel = np.nonzero((t >= shot.start - 1e-6) & (t < shot.end - 1e-6))[0]
            if not len(sel):
                continue
            who = ids.get(shot.subject or "")
            group = [who] if who else cast
            if not who and shot.size in ("close", "extreme_close") and cast:
                group = [cast[0]]
            if group:
                ground = np.mean([perform.smooth(o["hips"][sel], 9) for o in group], 0)
                heads = np.mean([perform.smooth(o["head"][sel], 9) for o in group], 0)
                H, yaw = max(o["h"] for o in group), group[0]["yaw"]
                xs = [o["hips"][sel[0], :2] for o in group]
                spread = max(float(np.linalg.norm(p - q)) for p in xs for q in xs)
            else:
                ground, heads, H, yaw, spread = np.zeros((len(sel), 3)), np.tile([0, 0, 1.6], (len(sel), 1)), 1.75, 0.0, 0.0
            if len(group) > 1 and all(q["pair"] or q["c"].get("looks_at") in ids for q in group):
                yaw = 0.0  # two people facing each other are seen from the side
            moving = bool(group) and group[0]["action"] in filmplan.MOVERS
            fr = filmplan.framing(shot, H, float(heads[:, 2].mean()), spread, aspect)
            size = "medium" if spread > 0.4 and shot.size in ("close", "extreme_close") else shot.size
            face = size in ("close", "extreme_close")
            u = np.array([filmplan.ease(x) for x in (t[sel] - shot.start) / max(shot.end - shot.start, 1e-3)])
            az = filmplan.swing(shot.angle, shot.side, yaw, pick)
            near = np.full(len(sel), 1.0)
            turn = np.zeros(len(sel))
            rise = np.zeros(len(sel))
            if shot.move == "push_in":
                near = 1.09 - 0.17 * u
            elif shot.move == "pull_out":
                near = 0.92 + 0.2 * u
            elif shot.move == "orbit":
                turn = (u - 0.5) * math.radians(20) * shot.side
            elif shot.move == "crane":
                rise = 1.25 * (1 - u)
            elif shot.move == "track" and not moving:
                turn = (u - 0.5) * math.radians(9) * shot.side
            follow = ground if moving and (shot.move != "static" or shot.size != "wide") else np.tile(ground[len(ground) // 2], (len(sel), 1))
            at = heads.copy()
            # Faces sit above the middle when there are lyrics, which run along the lower part of the picture.
            at[:, 2] = heads[:, 2] - (0.055 if self.lines else 0.02) * H if face else fr["aim"]
            if not face:
                at[:, :2] = ground[:, :2]
            if size == "medium":
                at[:, :2] = 0.5 * at[:, :2] + 0.5 * heads[:, :2]
            level = {"low": 0.42 if size in ("wide", "full") else 0.95, "high": 2.7 if size in ("wide", "full") else 2.05}.get(shot.angle)
            z = level if level is not None else min(1.62, fr["aim"] + (0.3 if size in ("wide", "full") else 0.04 * H))
            if face:
                z = heads[:, 2].mean() + {"low": -0.32, "high": 0.4}.get(shot.angle, 0.0)
            flat = np.sqrt(np.maximum(fr["dist"] ** 2 - (z - fr["aim"]) ** 2, 0.5))

            def stand(angle):
                ang = angle + turn
                out = np.stack([follow[:, 0] + np.sin(ang) * flat * near, follow[:, 1] - np.cos(ang) * flat * near, z + rise], 1)
                if face:  # keep the head's own place, not the feet's
                    out[:, :2] += at[:, :2].mean(0) - ground[:, :2].mean(0)
                return out

            c = stand(az)
            if shot.angle == "over_shoulder" and len(cast) > 1 and group:
                other = next((o for o in cast if o is not group[0]), None)
                op, sp = other["head"][sel].mean(0), heads.mean(0)
                d = (op - sp)[:2] / max(np.linalg.norm((op - sp)[:2]), 1e-3)
                side = np.array([-d[1], d[0]]) * shot.side
                c = np.tile([*(op[:2] + d * 0.75 + side * 0.33), op[2] + 0.06], (len(sel), 1)) + (follow - follow.mean(0)) * (1.0 if moving else 0.0)
                at = heads.copy()
                fr["lens"] = 50.0
            else:
                blockers = [o for o in cast if o not in group]
                for turned in (0.0, 0.5, -0.5, 0.9, -0.9):  # step round anyone standing in the way
                    c = stand(az + turned)
                    if not any(_between(c[len(c) // 2, :2], at[len(at) // 2, :2], o["hips"][sel].mean(0)[:2]) for o in blockers):
                        break
            shake = (0.006 + 0.012 * self.energy[sel]) * (2.6 if shot.move == "handheld" else 0.35 if shot.move == "static" else 1.0) * min(fr["dist"] / 2.5, 1.6)
            wob = np.array([[hash_noise(seed + q, x * r) for q, r in ((1, 1.1), (2, 1.3), (3, 1.0), (4, 1.7), (5, 1.5), (6, 1.4))] for x in t[sel]])
            c = c + wob[:, :3] * shake[:, None]
            c[:, 2] = np.maximum(c[:, 2], 0.22)
            at = at + wob[:, 3:] * shake[:, None] * 0.7
            # A little off centre, looking room on the side they face, as a cameraman would.
            right = np.cross(at - c, [0, 0, 1.0])
            right /= np.maximum(np.linalg.norm(right, axis=1, keepdims=True), 1e-6)
            facing = np.array([math.sin(yaw), -math.cos(yaw), 0])
            room = float(np.sign((right @ facing).mean()) * min(abs((right @ facing).mean()), 1.0)) if group and len(group) == 1 else 0.0
            at = at + right * room * (0.07 if size == "wide" else 0.12) * picture_width(fr, aspect)
            pos[sel], aim[sel] = c, at
            lens[sel], fstop[sel] = fr["lens"], fr["fstop"]
            subject[sel] = heads * [1, 1, 0] + np.stack([0 * u, 0 * u, heads[:, 2] - 0.12 * H], 1)
            focus[sel] = np.linalg.norm((heads if group else at) - c, axis=1)
            cuts.append(sel[0])
            stands.append((int(self.f[sel[0]]), float(c[:, 0].mean()), float(c[:, 1].mean())))
            d = at[0] - c[0]
            if yaw0 is None:
                yaw0 = math.atan2(d[1], d[0])
            cams.append((sel, az, pick2))
        rot = np.zeros((n, 3))
        for sel, _, _ in cams:
            rot[sel] = pan(pos[sel], aim[sel])
        self.cuts = cuts
        self._keyed(self.cam, {"location": pos, "rotation_euler": rot})
        self._keyed(data, {"lens": lens[:, None], "dof.focus_distance": focus[:, None], "dof.aperture_fstop": fstop[:, None]}, scalar=True)
        return dict(pos=pos, aim=aim, lens=lens, focus=focus, subject=subject, yaw=yaw0 or 0.0, stands=stands, rot=rot)

    def _keyed(self, target, channels: dict, scalar: bool = False) -> None:
        """Keys whole arrays, holding each shot's last value right up to the cut so motion blur never smears across it."""
        rows, at = [], []
        cuts = set(int(c) for c in self.cuts[1:])
        for k in range(len(self.f)):
            if k in cuts:
                rows.append(k - 1)
                at.append(self.f[k] - 0.02)  # Blender merges keys less than 0.01 of a frame apart
            rows.append(k)
            at.append(float(self.f[k]))
        curves = _Curves(target)
        for path, values in channels.items():
            curves.set(path, np.asarray(values)[rows], np.array(at, dtype=np.float32), scalar=scalar)

    # ------------------------------------------------------------------ light, things, words

    def _lights(self, style: dict, cam: dict, pulse: np.ndarray) -> None:
        """A soft key light to one side of the camera and an edge light behind, moving with whoever is on screen."""
        n = len(self.t)
        level = self.place.level
        back = cam["pos"] - cam["subject"]
        around = np.arctan2(back[:, 0], -back[:, 1])
        for name, side, high, dist, size, ratio, color, follow in (
            ("key", style["side"], 1.1, 2.7, 1.6, style["key"], style["key_color"], 0.0),
            ("rim", -150.0, 1.5, 2.6, 0.7, style["rim"], style["rim_color"], 0.35),
        ):
            if ratio <= 0:
                continue
            light = bpy.data.lights.new(name, "AREA")
            light.shape, light.size, light.color = "DISK", size, color
            o = bpy.data.objects.new(name, light)
            self.scene.collection.objects.link(o)
            o.visible_camera = False
            ang = around + math.radians(side)
            at = cam["subject"] + np.stack([np.sin(ang) * dist, -np.cos(ang) * dist, np.full(n, high)], 1)
            d2 = dist**2 + high**2
            watts = ratio * (1 + 3.5 * self.place.dark) * level * math.pi**2 * d2 * (1 + follow * pulse * self.energy)
            self._keyed(o, {"location": at, "rotation_euler": pan(at, cam["subject"])})
            self._keyed(light, {"energy": watts[:, None]}, scalar=True)

    def _furnish(self, spec: dict, cast: list[dict], location: dict, rng) -> None:
        """What people sit and lean on, and the scene's props."""
        wanted = [p for p in spec.get("props") or [] if p != "house"]  # houses are in the photograph or not at all
        sitters = [o for o in cast if o["action"] == "sit" and not o["pair"]]
        if self.seat == "bench" and sitters:
            if "bench" in wanted:
                wanted.remove("bench")
            self._seat(None, sitters)
        elif self.seat in ("chair", "stool"):
            for o in sitters:
                self._seat(CHAIR if self.seat == "chair" else STOOL, [o])
        for o in cast:
            if o["action"] == "lean" and location["setting"] != "room":
                root, _, _ = places.import_model(PROP_MODELS["lamp"], "leanpost")
                back = o["p"].joints(o["sk"])[:, o["sk"].index("Spine1")].mean(0)
                at = direct.to_world(back[None] + np.array([[0, 0.17 * 1.0, 0]]), np.array([o["yaw"]]), o["place"][:1])[0]
                root.location = (at[0], at[1], 0.0)
                if "lamp" in wanted:
                    wanted.remove("lamp")
        moving = bool(cast) and cast[0]["action"] in filmplan.MOVERS
        reach = abs(cast[0]["hips"][-1, 0] - cast[0]["hips"][0, 0]) / 2 if moving else 0.0
        homes = {"lamp": (2.3, 2.4), "bench": (-2.4, 2.2), "tree": (-4.4, 5.0), "suitcase": (0.55, 0.12), "campfire": (1.15, -0.55), "fence": (0.0, 3.4), "signpost": (2.0, 1.6)}
        for kind in wanted:
            x, y = homes.get(kind, (3.0, 3.0))
            spots = [x] if not moving or kind in ("suitcase", "campfire", "signpost") else list(np.arange(-reach - 4, reach + 5, 11.0) + x)[:6]
            for q in spots:
                if kind == "bench":
                    root = places.bench("bench")
                    root.location, root.rotation_euler.z = (q, y, 0.0), 0.35
                elif kind in PROP_MODELS:
                    root, _, _ = places.import_model(PROP_MODELS[kind], kind)
                    root.location = (q, y, 0.0)
                    root.rotation_euler.z = rng.uniform(-0.4, 0.4)
                    if kind == "suitcase":
                        root.scale = (0.45,) * 3
                    if kind == "campfire":
                        self._fire(q, y)
                    if kind == "lamp" and (spec.get("time_of_day") in ("night", "dusk")):
                        world.point_light("lamplight", (q, y - 0.3, 3.6), 120.0 * self.place.level / 0.3, (1.0, 0.74, 0.45), 0.12)
                else:
                    before = set(bpy.data.objects)
                    world.build_prop(kind, (0.0, 0.0, 0.0), q, rng)
                    for o in set(bpy.data.objects) - before:
                        if o.parent is None:
                            o.location.y += y - 2.3

    def _seat(self, model: str, sitters: list[dict]) -> None:
        yaw = sitters[0]["yaw"]
        hips = np.mean([o["hips"].mean(0) for o in sitters], 0)
        if model is None:
            root = places.bench("seat")
            root.scale.z = (hips[2] - 0.055 * sitters[0]["h"]) / places.SEAT_H
            root.rotation_euler.z = yaw
            root.location = (hips[0] + math.sin(yaw) * 0.03, hips[1] - math.cos(yaw) * 0.03, 0.0)
            return
        root, size, verts = places.import_model(model, "seat")
        # The seat is the highest flat part that is well inside the footprint and below the back rest.
        inner = verts[(np.abs(verts[:, 0]) < size[0] * 0.3) & (np.abs(verts[:, 1]) < size[1] * 0.18)]
        low = inner[inner[:, 2] < 0.62]
        seat = float(np.percentile(low[:, 2], 97)) if len(low) else 0.45
        under = hips[2] - 0.055 * sitters[0]["h"]
        root.scale.z = min(max(under / seat, 0.7), 1.35)
        back = np.array([-math.sin(yaw), math.cos(yaw)])
        ahead = verts[verts[:, 2] > 0.75 * size[2]][:, 1].mean() if size[2] > 0.6 else 1.0  # which side the back rest is on
        root.rotation_euler.z = yaw + (0.0 if ahead > 0 else math.pi)
        root.location = (*(hips[:2] - back * 0.06), 0.0)

    def _fire(self, x: float, y: float) -> None:
        from . import materials

        glow = materials.emissive("flame", "#ff8a2a", 14.0)
        rng = random.Random(3)
        for k in range(7):
            r, h = rng.uniform(0.04, 0.09), rng.uniform(0.2, 0.5)
            o = world.ico(f"flame{k}", (x + rng.uniform(-0.12, 0.12), y + rng.uniform(-0.12, 0.12), 0.16 + h / 2), 1.0, glow, (r, r, h / 2))
            values = np.array([[0.7 + 0.45 * hash_noise(k * 7.1, q * 9)] for q in self.t]) * h / 2
            curve = _Curves(o)
            curve.set("scale", np.concatenate([np.full((len(values), 2), r), values], 1), self.f.astype(np.float32))
        light = world.point_light("firelight", (x, y, 0.55), 100.0, (1.0, 0.5, 0.18), 0.15)
        light = light if hasattr(light, "data") else bpy.data.objects["firelight"]
        flick = np.array([[1 + 0.35 * hash_noise(4.2, q * 8)] for q in self.t]) * 90.0
        _Curves(light.data).set("energy", flick, self.f.astype(np.float32), scalar=True)

    def _text(self, f0: int, f1: int) -> bool:
        """Lyrics and title cards, in a scene of their own laid over the picture, so neither focus nor anyone's shoulder ever hides a word.
        Only the lines sung in this section, and their neighbours (which time their fades). False if there is nothing to show."""
        fps, settings, meta = self.fps, self.settings, self.props.get("meta") or {}
        words = self.words
        words.render.fps = fps
        words.render.resolution_x, words.render.resolution_y = self.size
        words.frame_start, words.frame_end = f0, f1 - 1
        words.render.engine = "BLENDER_EEVEE"
        words.eevee.taa_render_samples = 8
        words.render.film_transparent = True
        data = bpy.data.cameras.new("words")
        data.lens = lyric_text.REF_LENS
        eye = bpy.data.objects.new("words", data)
        words.collection.objects.link(eye)
        words.camera = eye
        pal = (self.plan.get("global") or {}).get("palette") or []
        colors = ("#ffffff", pal[-1] if pal else "#ff9f1c")
        a, b = f0 / fps, f1 / fps
        shown = False
        near = [k for k, line in enumerate(self.lines) if line["end"] > a - 2.5 and line["start"] < b + 1.5]
        if near:
            some = self.lines[max(near[0] - 1, 0) : near[-1] + 2]
            lyric_text.build(words, eye, some, fps, colors, self.n_frames, self.size, settings.get("lyric_fade", "gentle"))
            shown = True
        cover = ((self.props.get("pictures") or {}).get("cover") or {}).get("path")
        if meta.get("title") or meta.get("artist") or cover:
            how = dict(cover_path=cover, cover_layout=settings.get("title_cover_layout", "above"), cover_pan=settings.get("title_cover_pan", False))
            window = title_window(self.lines) if settings.get("title_card", True) else 0.0
            if window > 0 and a < window:
                lyric_text.build_title(words, eye, meta.get("title") or "", meta.get("artist") or "", window, fps, colors, self.size, **how)
                shown = True
            close = title_close_window(self.lines, self.duration) if settings.get("title_card_end", False) else 0.0
            if close > 0 and b > self.duration - close - 0.1:
                lyric_text.build_title(words, eye, meta.get("title") or "", meta.get("artist") or "", close, fps, colors, self.size, start_s=self.duration - close, **how)
                shown = True
        return shown

    def _symbol(self, rig, f: int, k: int, lead: dict, cam: dict, age: float) -> None:
        head, h = lead["head"][k], lead["h"]
        right = np.array([math.cos(cam["rot"][k, 2]), math.sin(cam["rot"][k, 2]), 0.0])
        at = head + right * 0.26 * h + np.array([0, 0, h * (0.06 + 0.16 * age / rules.SYMBOL_S)])
        rig.place(f, tuple(at), h * 0.13 * rules.symbol_size(age), float(cam["rot"][k, 2]))


def picture_width(fr: dict, aspect: float) -> float:
    """Width of the picture at the subject, metres."""
    return fr["dist"] * 36.0 / fr["lens"] * (1.0 if aspect >= 1 else aspect)


def _between(cam: np.ndarray, target: np.ndarray, p: np.ndarray, clear: float = 0.42) -> bool:
    d = target - cam
    u = float(np.clip((p - cam) @ d / max(d @ d, 1e-6), 0, 0.92))
    return float(np.linalg.norm(cam + d * u - p)) < clear
