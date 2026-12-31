"""Claude writes the storyboard: a small cast plus one scene per song section, drawn from the renderer's library."""

import json
import re

import anthropic
from pydantic import BaseModel, Field

from typing import get_args

from app.models import (
    Accessory,
    Action,
    Age,
    AnalysisData,
    Ancestry,
    Character,
    ContactKind,
    CrowdAction,
    CrowdAttention,
    CrowdColors,
    CustomObject,
    Expression,
    EyeColor,
    FacialHair,
    Gender,
    Hair,
    Hat,
    Held,
    Illustration,
    Lighting,
    Lyrics,
    Makeup,
    Manner,
    ObjectSize,
    Outfit,
    Placement,
    Project,
    Prop,
    Scene,
    SceneCharacter,
    SceneObject,
    SceneRedo,
    Setting,
    ShotAngle,
    ShotMove,
    ShotSize,
    Storyboard,
    StylePlan,
    Symbol,
    TimeOfDay,
    Weather,
)
from app import locations
from app.style_plan import _brief, _call_json, _clamp, _hex, directions_block

SYSTEM = """You are the storyboard artist for a music video drawn entirely in code as flat, stylized illustration.
Characters are flat figures with simple faces; emotion comes from expression, posture, action, setting, light and weather.
Given a song's meaning, mood, structure and lyrics, you design a cast and one scene per song section.

Rules:
- The creator's directions come first in the request and are the main brief. A section that has one must visibly be about it: choose the setting, time of day, weather, props, objects, characters and action it points to; restate it in the scene's description; list the concrete things it names (a river, a lighthouse, a stone bridge, a market) in the scene's "include", which the backdrop painting must show clearly; and when it names a single object the fixed props do not have, also define it under "new_objects" and place it in the scene with "objects". Do not drop a thing the creator asked for because it is not in the lists below.
- Choose only from the allowed values; the renderer supports nothing else.
- Cast: usually ONE protagonist (id like "hero", lowercase letters/digits/underscores). Add a second character only if the song is clearly about two people. Give them a short description, a gender (male or female, to match who they are), a hair style, an outfit, optionally a hat (cowboy, beanie, cap, top_hat, beret, sun_hat, or helmet, an ancient crested warrior's helmet that goes with the armor outfit); the "robe" outfit is a long, belted prophet's robe, for biblical, mythic or visionary characters; "armor" is an ancient warrior's bronze breastplate, shoulder guards, bracers and greaves over a leather strip skirt, for soldiers, gladiators, heroes and epic battles and up to two accessories (glasses, sunglasses, scarf, headphones, backpack) when they say something about who the character is, and five hex colors (body, hair, top, bottom, accent). Pick clothing colors that stand out against the scene palette you are given, and keep the same cast across every scene. The outfits and hats beginning with "BoM-" dress people of the Book of Mormon and other ancient Near Eastern or biblical stories; prefer them to "robe" there, and never use them in a story set today. In them "top" colours the outer garment, "bottom" the one beneath, and "accent" the belt, borders and head cord: BoM-robe (belted, striped, elbow sleeves), BoM-open-robe (over-robe open in front; also for women), BoM-striped-robe (an elder or prophet), BoM-vest (long open vest over a calf-length tunic), BoM-tunic (short; a young or working man), BoM-jerkin (leather over a shirt; a hunter or traveller), BoM-tabard (panelled, over a white robe); with BoM-headscarf or BoM-headband as the hat.
- One scene per section, in order. Follow the song's arc: settings, time of day and weather should change with the story and the energy, not repeat for every section.
- Actions: walk/run for journeys and urgency, sit for reflection, slump for sadness or defeat, point for showing or accusing (toward the other character or the world), lean for ease and waiting (against a lamp, signpost or fence, which the renderer adds beside them), cross_arms for being closed off, cold or guarded, cheer for triumph (both arms up), look_up for hope or wonder, reach for longing, wave for greeting or farewell, dance and jump for joy or release, idle for stillness.
- Expressions (neutral, happy, sad, surprised, calm, determined) are simple dot-eye faces. Set one when the moment's feeling differs from what the action suggests (a sad walk, a calm sit after a storm); leave it out to let the action pick.
- "crowd" is the number (0-8) of background figures, who react to the beat. Set it for loneliness-in-a-crowd, parties, concerts, streets; set 0 for deliberate solitude; leave it out to let the renderer add a few in energetic sections.
- Props are set dressing (lamp, bench, tree, house, suitcase, campfire, fence, signpost). Use few, and only when they add to the story.
- A character can hold something ("holding": umbrella, suitcase, microphone, flowers, lantern, book, phone, flag, balloon, cup, sword, shield (a round warrior's shield), or guitar, which is played with both hands). Give an item only when the moment calls for it: a microphone or guitar for a singer, an umbrella in rain, a suitcase for leaving, flowers or a lantern for tenderness or hope, a book for reflection. Most scenes need none.
- With more than one character, "looks_at" says who a character looks at: another character's id (they turn to face each other) or "camera" for an address to the viewer. Use it where the two are connected in that moment; leave it out otherwise.
- "moods" follow the lyrics: the lyric lines are numbered under "lyric_lines". Add an entry (the line number and an expression) at a line where the feeling turns or lands: a sad line, a surprise, a moment of determination or calm. A mood lasts until the next one, so a few well-placed entries beat one per line; the scene's own expression is used wherever there is none.
- "contact" on ONE character of a pair makes them touch: {"partner": the other character's id, "kind": hug, hold_hands, high_five or arm_around}. The renderer stands the two together at the first character's place, facing each other for a hug or high five and side by side for holding hands or an arm round the shoulder, and poses both. Use it for a moment of real closeness or greeting between two characters who are both in the scene; a character can be in only one pair.
- "wear" on a scene's character changes what they wear in that scene only (outfit, hat as a hat name or "none", accessories as a list): use it when the story passes time or the mood changes, such as a coat in winter, a hat put on for the journey, a suit for a wedding. Leave it out almost everywhere; the cast's own look is the default.
- "cues" attach to lyric lines (numbered under "lyric_lines") like moods. A cue has a line number and a "symbol" (heart, star, rose, key, door, moon, bird, clock), which pops up beside the lead for a couple of seconds, and/or a "holding" item (as above) the lead takes up from that line until the next cue that holds something. Use a symbol only on a line that names the thing (a heart for love, a door for leaving, a clock for time, a bird for freedom); a few well-placed cues beat many.
- Everything else in the scene (cast, actions, expressions, props) serves the creator's direction for that section when it has one.
- Custom objects (listed under "Custom objects", if any) are the creator's own props. Place them in scenes where they fit, by object_id, using only the given ids; never invent ids.
- Each scene's description is one short line a non-technical reader can follow.
- Scenes may leave the protagonist out (an empty street, a window) when that serves the song."""


# What Claude writes. The SDK can only describe ranges, patterns and list limits to the model, so these accept any value of
# the right type and _cast/_scene repair it; one stray value must not fail the whole storyboard.
class LooseColors(BaseModel):
    body: str = Field(description="Hex color like #1a2b3c")
    hair: str = Field(description="Hex color like #1a2b3c")
    top: str = Field(description="Hex color like #1a2b3c")
    bottom: str = Field(description="Hex color like #1a2b3c")
    accent: str = Field(description="Hex color like #1a2b3c")


class LooseCharacter(BaseModel):
    id: str = Field(description='Short id of lowercase letters, digits and underscores, like "hero"')
    name: str = ""
    description: str = Field(default="", description="Who they are; shown in the editor and given to Claude for continuity")
    gender: str = Field(default="male", description="male or female, to match who they are")
    hair: str = "short"
    outfit: str = "tee"
    hat: str | None = None
    accessories: list[str] = Field(default_factory=list, description="At most 2")
    build: float = Field(default=1.0, description="Height scale, 0.85 to 1.15")
    colors: LooseColors


# Choices are plain text here, not enums: the API compiles the output schema into a grammar and refuses one with this many
# enum values. The allowed words are listed in the instructions (see _vocabulary) and checked afterwards.
class LooseWear(BaseModel):
    outfit: str | None = None
    hat: str | None = Field(default=None, description='A hat name, or "none" to take their hat off')
    accessories: list[str] | None = Field(default=None, description="At most 2; an empty list takes them off")


class LooseContact(BaseModel):
    partner: str = Field(description="Another character's id in the scene")
    kind: str


class LooseSceneCharacter(BaseModel):
    character_id: str
    action: str = "idle"
    expression: str | None = None
    placement: str = "center"
    facing: str = "right"
    holding: str | None = None
    looks_at: str | None = Field(default=None, description='Another character\'s id in the scene, or "camera"')
    wear: LooseWear | None = None
    contact: LooseContact | None = None


class LooseSceneObject(BaseModel):
    object_id: str
    placement: str = "right"


class LooseScene(BaseModel):
    section_ref: int
    description: str = Field(default="", description="One-line storyboard note")
    setting: str
    time_of_day: str = "night"
    weather: str = "clear"
    characters: list[LooseSceneCharacter] = Field(default_factory=list, description="At most 3")
    crowd: int | None = Field(default=None, description="Background figures, 0 to 8; leave out to let the renderer decide")
    props: list[str] = Field(default_factory=list, description="At most 4")
    objects: list[LooseSceneObject] = Field(default_factory=list, description="At most 3")
    include: list[str] = Field(default_factory=list, description="Short phrases for the concrete things from the creator's direction that the backdrop must show clearly, at most 6")


class LooseMood(BaseModel):
    line: int = Field(description="Number of the lyric line, as given under lyric_lines")
    expression: str


class LooseCue(BaseModel):
    line: int = Field(description="Number of the lyric line, as given under lyric_lines")
    symbol: str | None = None
    holding: str | None = None


class LooseNewObject(BaseModel):
    id: str = Field(description='Short id of lowercase letters, digits and underscores, like "lighthouse"')
    name: str = ""
    description: str = Field(default="", description="What it looks like; given to the artist who draws it")
    size: str = "medium"


class LooseRedo(BaseModel):
    scene: LooseScene
    new_objects: list[LooseNewObject] = Field(default_factory=list, description="Single objects the creator's direction names that the fixed props and existing objects lack; at most 2")


class LooseStoryboard(BaseModel):
    cast: list[LooseCharacter] = Field(default_factory=list, description="Usually one character, at most 6")
    scenes: list[LooseScene] = Field(default_factory=list)
    moods: list[LooseMood] = Field(default_factory=list, description="The lead's expression at chosen lyric lines")
    cues: list[LooseCue] = Field(default_factory=list, description="Symbols and held items at chosen lyric lines")
    new_objects: list[LooseNewObject] = Field(default_factory=list, description="Single objects the creator's directions name that the fixed props lack; at most 4. Place them in scenes with each scene's objects")


# What the realistic renderer's director adds to the same storyboard.
class LooseShot(BaseModel):
    size: str = "medium"
    angle: str = "eye"
    move: str = "push_in"
    subject: str | None = Field(default=None, description="Id of the character it is about; leave out to frame everyone")
    hold: float = Field(default=1.0, description="Length compared with the scene's other shots, 0.5 to 3")


class FilmSceneCharacter(LooseSceneCharacter):
    manner: str | None = None


class FilmCharacter(LooseCharacter):
    age: str = "young"
    weight: float | None = Field(default=None, description="-1 slim to 1 heavy; leave out for an ordinary build")
    muscle: float | None = Field(default=None, description="0 soft to 1 muscular; leave out for an ordinary build")
    ancestry: str | None = None
    eye_color: str | None = None
    freckles: float | None = Field(default=None, description="0 to 1")
    facial_hair: str | None = None
    makeup: str | None = None


class FilmScene(LooseScene):
    location: str = Field(description="Id of a place from the list of locations")
    lighting: str = "natural"
    shots: list[LooseShot] = Field(default_factory=list, description="3 to 6 shots, in order")
    characters: list[FilmSceneCharacter] = Field(default_factory=list, description="At most 3")
    crowd_outfits: list[str] = Field(default_factory=list, description="What the background people wear; leave empty for everyday clothes")
    crowd_colors: str | None = None
    crowd_action: str | None = None
    crowd_attention: str | None = None


class FilmRedo(BaseModel):
    scene: FilmScene


class FilmStoryboard(BaseModel):
    treatment: str = Field(default="", description="The film in a short paragraph: the story, the look, and how both develop over the song")
    cast: list[FilmCharacter] = Field(default_factory=list, description="Usually one or two characters, at most 6")
    scenes: list[FilmScene] = Field(default_factory=list)
    moods: list[LooseMood] = Field(default_factory=list, description="The lead's expression at chosen lyric lines")
    cues: list[LooseCue] = Field(default_factory=list, description="Held items at chosen lyric lines")


MAX_CAST = 6
DEFAULT_COLORS = {"body": "#d9a37e", "hair": "#2b1d14", "top": "#3a6ea5", "bottom": "#2e2e3a", "accent": "#e85d4a"}


def _ident(raw: str, fallback: str = "") -> str:
    return re.sub(r"[^a-z0-9_]+", "_", raw.strip().lower()).strip("_")[:40] or fallback


def _words(literal) -> tuple[str, ...]:
    return get_args(literal)


GENDERS, HAIRS, OUTFITS, HATS, ACCESSORIES = _words(Gender), _words(Hair), _words(Outfit), _words(Hat), _words(Accessory)
SETTINGS, TIMES, WEATHERS, PROPS = _words(Setting), _words(TimeOfDay), _words(Weather), _words(Prop)
ACTIONS, EXPRESSIONS, PLACEMENTS, HELD, SYMBOLS = _words(Action), _words(Expression), _words(Placement), _words(Held), _words(Symbol)
CONTACTS, SIZES = _words(ContactKind), _words(ObjectSize)
CROWD_ACTIONS, CROWD_COLORS, CROWD_ATTENTION = _words(CrowdAction), _words(CrowdColors), _words(CrowdAttention)
AGES, MANNERS, LIGHTINGS = _words(Age), _words(Manner), _words(Lighting)
ANCESTRIES, EYE_COLORS, FACIAL_HAIR, MAKEUP = _words(Ancestry), _words(EyeColor), _words(FacialHair), _words(Makeup)
SHOT_SIZES, SHOT_ANGLES, SHOT_MOVES = _words(ShotSize), _words(ShotAngle), _words(ShotMove)


FILM = """You are the director and cinematographer of a live-action music video, filmed with lifelike people in real, photographed places.
The people move with motion-captured human performance; the places are 360-degree photographs that also light them. Think like a filmmaker, not an illustrator: a believable person, in a believable place, in good light, doing one simple true thing, seen from a well-chosen spot.
Given a song's meaning, mood, structure and lyrics, you write a treatment, cast it, and plan one scene per song section.

What makes it look real:
- Restraint. People in good music videos mostly walk, stand, sit, look, sing and wait. Save dance, jump, cheer and run for the moments the music earns. Avoid costume and props that look like a school play.
- Place and light carry the feeling. Choose each location for its mood, not just its subject, and keep a consistent palette: neighbouring scenes should feel like the same film.
- Faces. Every scene with a person needs a medium or close shot of them.

Rules:
- The creator's directions come first in the request and are the main brief. A section that has one must visibly be about it: choose the location, time, weather, cast and action that come closest to what it describes, and restate it in the scene's description. When no location shows exactly what was asked for, take the nearest in feeling and landscape. List the concrete things it names in "include" as a note for the creator.
- Choose only from the allowed values and the listed locations; nothing else can be filmed.
- "treatment": 3 to 6 plain sentences: who we follow, what changes from the first scene to the last, the visual idea and palette, and what images return.
- Cast: usually ONE lead (id like "hero", lowercase letters/digits/underscores); add a second person only if the song is about two people. Give a gender, an "age" (young, middle, old), hair, an outfit and five hex colours. "body" is skin colour and must be a natural human skin tone; "hair" a natural hair colour; "top", "bottom" and "accent" real clothing colours: muted, washed or deep (rust, navy, charcoal, olive, cream, burgundy), never neon or primary. Everyday outfits (tee, shirt, hoodie, jacket, coat, suit, dress, skirt, sporty, overalls) look best; robe and armor only for a story that is truly ancient or mythic. Hats and accessories only when they say something about the person. The outfits and hats beginning with "BoM-" dress people of the Book of Mormon and other ancient Near Eastern or biblical stories; prefer them to "robe" there, and never use them in a story set today. In them "top" colours the outer garment, "bottom" the one beneath, and "accent" the belt, borders and head cord: BoM-robe (belted, striped, elbow sleeves), BoM-open-robe (over-robe open in front; also for women), BoM-striped-robe (an elder or prophet), BoM-vest (long open vest over a calf-length tunic), BoM-tunic (short; a young or working man), BoM-jerkin (leather over a shirt; a hunter or traveller), BoM-tabard (panelled, over a white robe); with BoM-headscarf or BoM-headband as the hat.
- Looks, for each person, only where they say something about who they are: "weight" and "muscle" (a dancer, a dock worker), "eye_color", "freckles", "facial_hair", "makeup" (natural by day, evening or dramatic on a stage or a night out). "ancestry" shapes the face and must agree with the skin colour; give it when the directions or the story make it plain, otherwise leave it out. Cast people of all kinds, not the same handsome face every time.
- "location": the id of a place below. It fixes the setting; set "setting" to the heading it is listed under, and "time_of_day" and "weather" normally to its own. A place can also be used later in the day than photographed (a day place at dusk or night is regraded and darkened), but never earlier. Rain can fall anywhere outdoors and wets the ground; choose "snow" only for places listed with snow; fog can be added to any outdoor place.
- Return to a place when the story returns; otherwise give each section its own. Move through the day: let time of day tell the arc.
- "lighting": natural (as photographed; the usual choice), golden (warm, low back light), moody (dim, one strong side light), silhouette (dark figures against the place: for sunsets, windows and horizons), neon (magenta and cyan; city nights and bars), stage (bright key from the front, dark surroundings; performance scenes in theatres, studios and halls).
- Actions: walk for journeys (it reads best of all), idle for standing, listening, singing; sit, lean, look_up, reach, slump, cross_arms, point, wave, run, dance, jump, cheer. "manner" sets how it is performed: tender, joyful, confident, weary, restless; leave it out for an ordinary, unforced performance.
- "shots": 3 to 6 per scene, in the order they appear; the editor cuts between them on the downbeats and runs through them again if the section is longer. Each has a size (wide: the person small in the place; full: head to foot; medium: waist up; close: the face; extreme_close: eyes and mouth), an angle (eye, low: strong or free, high: small or alone, profile, behind: we look where they look, over_shoulder: across one person at the other), and a camera move (static, push_in, pull_out, orbit, track: moves along with someone walking, crane: comes down from above, handheld: nervous or alive). Open with the place, then come closer. Vary size between neighbours by at least one step. Someone walking or running wants track shots. Use one move with a purpose, not a different trick each time. "subject" names the person a shot is about when there are two or more; "hold" makes a shot longer (up to 3) or shorter (down to 0.5) than the others.
- Quiet sections want few, long, slow shots; loud ones more shots, lower angles, handheld and wide.
- Expressions (neutral, happy, sad, surprised, calm, determined): set one per character and scene; small feelings read as real. "moods" are lyric lines (numbered under "lyric_lines") where the lead's feeling turns; a few well-placed ones.
- "holding": umbrella (in rain), suitcase (leaving), microphone or guitar (performing), flowers, lantern, book, phone, cup. Most scenes need none. Items at a lyric line go in "cues" with the line number; avoid "symbol".
- With two or more people, "looks_at" says who someone looks at (an id in the scene, or "camera" to sing to the viewer). "contact" on ONE of a pair makes them touch: {"partner": id, "kind": hug, hold_hands, high_five or arm_around}. Use it once or twice in a film, where it matters.
- "crowd" (0-8) puts other people in the background: streets, markets, stations and parties need some; set 0 for solitude. When there are some, make them belong to the story and its period: "crowd_outfits" (one or more outfits, mixed among them: robes for a biblical crowd, armor for an army; empty for everyday clothes today), "crowd_colors", "crowd_action" (what they all do; leave it out to let them follow the music) and "crowd_attention": lead (they watch the lead), camera, or own (minding their own business).
- "props": real things in the place: bench, lamp, tree, suitcase, campfire, fence, signpost. A bench gives someone sitting outdoors a seat (without one, people in fields, woods and on beaches sit on the ground). Usually none.
- "wear" changes a character's clothes for one scene when the story passes time or the weather turns (a coat in snow).
- Leave the lead out of a scene now and then if an empty place says more.
- Each scene's description is one short line a non-technical reader can follow."""


def _vocabulary() -> str:
    """The words Claude may use for each choice, in the instructions, since the output schema no longer lists them."""
    rows = [
        ("setting", SETTINGS), ("time_of_day", TIMES), ("weather", WEATHERS), ("props", PROPS), ("placement (of a character or object)", PLACEMENTS), ("facing", ("left", "right")),
        ("action", ACTIONS), ("expression", EXPRESSIONS), ("holding", HELD), ("contact kind", CONTACTS), ("symbol (in cues)", SYMBOLS),
        ("gender", GENDERS), ("hair", HAIRS), ("outfit (also in wear)", OUTFITS), ("hat (also in wear, where \"none\" removes it)", HATS), ("accessories", ACCESSORIES), ("object size", SIZES),
    ]
    return "\n\nAllowed values (use exactly these words, written like this; anything else is ignored and replaced by a default):\n" + "\n".join(f"- {name}: {', '.join(words)}" for name, words in rows)


SYSTEM += _vocabulary()
FILM_SYSTEM = (
    FILM
    + f"\n\nLocations (id, time of day, look):\n{locations.listing()}"
    + _vocabulary()
    + "\n"
    + "\n".join(f"- {name}: {', '.join(words)}" for name, words in (("age", AGES), ("ancestry", ANCESTRIES), ("eye_color", EYE_COLORS), ("facial_hair", FACIAL_HAIR), ("makeup", MAKEUP), ("manner", MANNERS), ("lighting", LIGHTINGS), ("crowd_outfits", OUTFITS), ("crowd_colors", CROWD_COLORS), ("crowd_action", CROWD_ACTIONS), ("crowd_attention", CROWD_ATTENTION), ("shot size", SHOT_SIZES), ("shot angle", SHOT_ANGLES), ("shot move", SHOT_MOVES)))
)


def _filmed(project: Project) -> bool:
    return project.settings.renderer == "blender"


def _one(value: str | None, allowed: tuple[str, ...], default: str | None = None) -> str | None:
    """A choice if it is one of the allowed words (any case, spaces for underscores), else the default."""
    same = lambda w: w.strip().lower().replace(" ", "_").replace("-", "_")
    return next((w for w in allowed if same(w) == same(value or "")), default)


def _list_of(values: list[str] | None, allowed: tuple[str, ...], limit: int) -> list[str]:
    return list(dict.fromkeys(w for w in (_one(v, allowed) for v in values or []) if w))[:limit]


def _character(c: LooseSceneCharacter) -> dict:
    """One character in a scene, with every choice checked; what is not allowed falls back to the default."""
    wear = None
    if c.wear:
        hat = _one(c.wear.hat, (*HATS, "none"))
        accessories = None if c.wear.accessories is None else _list_of(c.wear.accessories, ACCESSORIES, 2)
        outfit = _one(c.wear.outfit, OUTFITS)
        wear = {"outfit": outfit, "hat": hat, "accessories": accessories} if (outfit or hat or accessories is not None) else None
    kind = _one(c.contact.kind, CONTACTS) if c.contact else None
    return {
        "character_id": _ident(c.character_id),
        "action": _one(c.action, ACTIONS, "idle"),
        "expression": _one(c.expression, EXPRESSIONS),
        "manner": _one(getattr(c, "manner", None), MANNERS),
        "placement": _one(c.placement, PLACEMENTS, "center"),
        "facing": _one(c.facing, ("left", "right"), "right"),
        "holding": _one(c.holding, HELD),
        "looks_at": c.looks_at,
        "wear": wear,
        "contact": {"partner": c.contact.partner, "kind": kind} if kind else None,
    }


def _share(x: float | None, low: float) -> float | None:
    return None if x is None else _clamp(x, low, 1)


def _cast(cast: list[LooseCharacter]) -> list[dict]:
    out: dict[str, dict] = {}
    for i, c in enumerate(cast):
        cid = _ident(c.id, f"character_{i + 1}")
        if cid in out:
            continue
        colors = {k: _hex(v) or DEFAULT_COLORS[k] for k, v in c.colors.model_dump().items()}
        out[cid] = {
            "name": c.name, "description": c.description, "id": cid, "colors": colors, "build": _clamp(c.build, 0.85, 1.15),
            "gender": _one(c.gender, GENDERS, "male"), "age": _one(getattr(c, "age", None), AGES, "young"), "hair": _one(c.hair, HAIRS, "short"), "outfit": _one(c.outfit, OUTFITS, "tee"),
            "hat": _one(c.hat, HATS), "accessories": _list_of(c.accessories, ACCESSORIES, 2),
            "weight": _share(getattr(c, "weight", None), -1), "muscle": _share(getattr(c, "muscle", None), 0), "freckles": _share(getattr(c, "freckles", None), 0),
            "ancestry": _one(getattr(c, "ancestry", None), ANCESTRIES), "eye_color": _one(getattr(c, "eye_color", None), EYE_COLORS),
            "facial_hair": _one(getattr(c, "facial_hair", None), FACIAL_HAIR, "none"), "makeup": _one(getattr(c, "makeup", None), MAKEUP, "none"),
        }
    return list(out.values())[:MAX_CAST]


TIME_ORDER = {"day": 0, "dawn": 1, "dusk": 1, "night": 2}
MAX_SHOTS = 8


def _filming(s: LooseScene, cast_here: set[str]) -> dict:
    """The realistic renderer's part of a scene: a known place, with the setting, time and weather it can really show, and its shots."""
    place = locations.BY_ID.get(_ident(getattr(s, "location", None) or ""))
    shots = []
    for shot in getattr(s, "shots", [])[:MAX_SHOTS]:
        subject = _ident(shot.subject or "")
        shots.append({
            "size": _one(shot.size, SHOT_SIZES, "medium"), "angle": _one(shot.angle, SHOT_ANGLES, "eye"), "move": _one(shot.move, SHOT_MOVES, "push_in"),
            "subject": subject if subject in cast_here else None, "hold": _clamp(shot.hold, 0.5, 3),
        })
    out = {"location": place["id"] if place else None, "lighting": _one(getattr(s, "lighting", None), LIGHTINGS), "shots": shots}
    out |= {
        "crowd_outfits": _list_of(getattr(s, "crowd_outfits", []), OUTFITS, len(OUTFITS)), "crowd_colors": _one(getattr(s, "crowd_colors", None), CROWD_COLORS),
        "crowd_action": _one(getattr(s, "crowd_action", None), CROWD_ACTIONS), "crowd_attention": _one(getattr(s, "crowd_attention", None), CROWD_ATTENTION),
    }
    if place:
        tod, weather = _one(s.time_of_day, TIMES, place["time"]), _one(s.weather, WEATHERS, place["weather"])
        # A photograph can be darkened into evening, not brightened into morning; and snow has to be on the ground already.
        if TIME_ORDER[tod] < TIME_ORDER[place["time"]] or place["setting"] == "room":
            tod = place["time"]
        if weather == "snow" and place["weather"] != "snow":
            weather = place["weather"]
        out |= {"setting": place["setting"], "time_of_day": tod, "weather": weather}
    return out


def _scene(s: LooseScene, cast_ids: set[str], object_ids: set[str]) -> dict:
    """References are matched the way ids were repaired, so "Hero" in a scene still finds the cast's "hero"."""
    characters = [_character(c) for c in s.characters]
    here = {c["character_id"] for c in characters}
    for c in characters:
        # A gaze must land on someone else who is in the scene, or the camera.
        target = c["looks_at"] and (c["looks_at"] if c["looks_at"] == "camera" else _ident(c["looks_at"]))
        c["looks_at"] = target if target == "camera" or (target in here and target != c["character_id"]) else None
    # A contact must name another character in the scene, and a character can be in only one pair.
    paired: set[str] = set()
    for c in characters:
        partner = c["contact"] and _ident(c["contact"]["partner"])
        ok = partner and partner in here and partner != c["character_id"] and not {c["character_id"], partner} & paired
        c["contact"] = {"partner": partner, "kind": c["contact"]["kind"]} if ok else None
        if ok:
            paired |= {c["character_id"], partner}
    objects = [{"object_id": _ident(o.object_id), "placement": _one(o.placement, PLACEMENTS, "right")} for o in s.objects]
    return {
        "section_ref": s.section_ref,
        "description": s.description,
        "setting": _one(s.setting, SETTINGS, "road"),
        "time_of_day": _one(s.time_of_day, TIMES, "night"),
        "weather": _one(s.weather, WEATHERS, "clear"),
        "characters": [c for c in characters if c["character_id"] in cast_ids][:3],
        "objects": [o for o in objects if o["object_id"] in object_ids][:3],
        "props": _list_of(s.props, PROPS, 4),
        "crowd": None if s.crowd is None else int(_clamp(s.crowd, 0, 8)),
        "include": list(dict.fromkeys(t[:60] for t in (i.strip() for i in s.include) if t))[:6],
        **(_filming(s, here & cast_ids) if isinstance(s, FilmScene) else {}),
    }


MAX_OBJECTS = 8


def _new_objects(draft: list[LooseNewObject], taken: set[str]) -> list[dict]:
    """Objects Claude defined for the creator's directions: ids made safe and unique, and the board's limit respected."""
    out: list[dict] = []
    for o in draft:
        oid = _ident(o.id, "")
        if not oid or oid in taken or len(taken) + len(out) >= MAX_OBJECTS:
            continue
        out.append({"id": oid, "name": o.name.strip()[:60], "description": o.description.strip()[:300], "size": _one(o.size, SIZES, "medium")})
        taken = taken | {oid}
    return out


def _direction(project: Project, ref: int) -> str:
    notes = project.section_descriptions
    return notes[ref].strip()[:2000] if 0 <= ref < len(notes) else ""


def _cues(draft: list[LooseCue], lyrics: Lyrics | None) -> list[dict]:
    """Like moods, line numbers become times; a cue that asks for nothing, or for a missing line, is dropped."""
    if not lyrics:
        return []
    at: dict[float, dict] = {}
    for c in draft:
        symbol, holding = _one(c.symbol, SYMBOLS), _one(c.holding, HELD)
        if 0 <= c.line < len(lyrics.lines) and (symbol or holding):
            at[round(lyrics.lines[c.line].start, 2)] = {"at": round(lyrics.lines[c.line].start, 2), "symbol": symbol, "holding": holding}
    return [at[t] for t in sorted(at)]


def _normalize(board: Storyboard, n_sections: int) -> Storyboard:
    """Drops what the renderer could not draw: duplicate cast/object ids, scenes for missing/duplicate sections, unknown characters and objects."""
    cast, seen_ids = [], set()
    for c in board.cast:
        if c.id not in seen_ids:
            seen_ids.add(c.id)
            cast.append(c)
    objects, object_ids = [], set()
    for o in board.objects:
        if o.id not in object_ids:
            object_ids.add(o.id)
            objects.append(o)
    scenes, seen_refs = [], set()
    for sc in board.scenes:
        if not 0 <= sc.section_ref < n_sections or sc.section_ref in seen_refs:
            continue
        seen_refs.add(sc.section_ref)
        scenes.append(
            sc.model_copy(
                update={
                    "characters": [ch for ch in sc.characters if ch.character_id in seen_ids],
                    "objects": [o for o in sc.objects if o.object_id in object_ids],
                }
            )
        )
    scenes.sort(key=lambda s: s.section_ref)
    return board.model_copy(update={"cast": cast, "objects": objects, "scenes": scenes})


def _context(
    project: Project, analysis: AnalysisData, lyrics: Lyrics | None, plan: StylePlan | None, objects: list[CustomObject] = ()
) -> str:
    palette = plan.global_.palette if plan else None
    note = f"\n\nScene palette (dark to light) from the style plan: {json.dumps(palette)}" if palette else ""
    if objects:
        listing = [o.model_dump(include={"id", "name", "description", "size"}) for o in objects]
        note += f"\n\nCustom objects: {json.dumps(listing)}"
    return _brief(project, analysis, lyrics) + note + _numbered(lyrics)


def _numbered(lyrics: Lyrics | None) -> str:
    """The lines with their numbers, so Claude can say which line a mood belongs to."""
    if not lyrics or not lyrics.lines:
        return ""
    return f"\n\nlyric_lines: {json.dumps([{'line': i, 'text': line.text} for i, line in enumerate(lyrics.lines)])}"


def _moods(draft: list[LooseMood], lyrics: Lyrics | None) -> list[dict]:
    """Line numbers become times, so a mood stays with its moment when lines are edited later."""
    if not lyrics:
        return []
    at = {}
    for m in draft:
        expression = _one(m.expression, EXPRESSIONS)
        if expression and 0 <= m.line < len(lyrics.lines):
            at[round(lyrics.lines[m.line].start, 2)] = expression
    return [{"at": t, "expression": e} for t, e in sorted(at.items())]


def _already_cast(kept: list[Character]) -> str:
    if not kept:
        return ""
    people = [c.model_dump(exclude={"svg", "keep", "face", "colors"}, exclude_none=True) for c in kept]
    return (
        f"\n\nThe creator has already cast these characters: {json.dumps(people)}\nThey are the leads, in this order. Use them in the scenes under exactly these ids and don't "
        f'change them. List in "cast" only further characters, with other ids, and only if the story needs them (at most {MAX_CAST - len(kept)}).'
    )


def generate_storyboard(
    project: Project,
    analysis: AnalysisData,
    lyrics: Lyrics | None,
    plan: StylePlan | None,
    client: anthropic.Anthropic,
    illustration: Illustration = "library",
    objects: list[CustomObject] = (),
    kept: list[Character] = (),
) -> Storyboard:
    film = _filmed(project)
    task = "Write the treatment, cast the film and plan a scene for every section of this song." if film else "Design the cast and a scene for every section of this song."
    user = f"{directions_block(project, analysis)}{task}{_already_cast(kept)}\n\n{_context(project, analysis, lyrics, plan, () if film else objects)}"
    draft = _call_json(client, user, FilmStoryboard if film else LooseStoryboard, project.settings.style_effort, system=FILM_SYSTEM if film else SYSTEM)
    # The creator's kept characters stay exactly as they are, whatever Claude wrote about them.
    keep_ids = {c.id for c in kept}
    cast = ([c.model_dump() for c in kept] + [c for c in _cast(draft.cast) if c["id"] not in keep_ids])[:MAX_CAST]
    # Objects Claude made for the creator's directions join the creator's own; their art is drawn with "Draw art".
    made = _new_objects(getattr(draft, "new_objects", []), {o.id for o in objects})
    cast_ids, object_ids = {c["id"] for c in cast}, {o.id for o in objects} | {o["id"] for o in made}
    # Art is drawn in separate calls, so a fresh storyboard starts without any; the illustration mode carries over.
    board = Storyboard.model_validate(
        {
            "illustration": illustration,
            "treatment": getattr(draft, "treatment", "").strip()[:4000],
            "cast": cast,
            "objects": [o.model_dump() for o in objects] + made,
            "scenes": [{**_scene(s, cast_ids, object_ids), "direction_used": _direction(project, s.section_ref)} for s in draft.scenes],
            "moods": _moods(draft.moods, lyrics),
            "cues": _cues(draft.cues, lyrics),
        }
    )
    return _normalize(board, len(analysis.sections))


def regenerate_scene(
    project: Project,
    analysis: AnalysisData,
    lyrics: Lyrics | None,
    plan: StylePlan | None,
    board: Storyboard,
    index: int,
    client: anthropic.Anthropic,
) -> SceneRedo:
    if not 0 <= index < len(analysis.sections):
        raise IndexError(index)
    film = _filmed(project)
    # Drawings are long and no use to Claude here.
    current = board.model_dump(exclude={"cast": {"__all__": {"svg"}}, "objects": {"__all__": {"svg"}}, "scenes": {"__all__": {"background_svg"}}})
    user = (
        f"{directions_block(project, analysis, index)}Here is the song:\n{_context(project, analysis, lyrics, plan, board.objects)}\n\nHere is the current storyboard:\n{json.dumps(current, indent=1)}\n\n"
        f"Redesign only the scene for section {index} with a fresh take that still fits the story. Use only characters from the existing cast{'' if film else ', and objects from the existing custom objects or ones you define under new_objects'}. "
        f"Return it with section_ref={index}."
    )
    draft = _call_json(client, user, FilmRedo if film else LooseRedo, project.settings.style_effort, system=FILM_SYSTEM if film else SYSTEM)
    old = next((s for s in board.scenes if s.section_ref == index), None)
    made = _new_objects(getattr(draft, "new_objects", [])[:2], {o.id for o in board.objects})
    # A scene redrawn for a drawn renderer keeps the place and light it had for the realistic one, if it is still set there.
    kept = {} if film or not old else {"location": old.location if old.setting == _one(draft.scene.setting, SETTINGS) else None, "lighting": old.lighting}
    # The old backdrop no longer matches the redesigned scene, so it is dropped; the per-scene mode choice is kept.
    scene = Scene.model_validate(
        {
            **_scene(draft.scene, {c.id for c in board.cast}, {o.id for o in board.objects} | {o["id"] for o in made}),
            **kept,
            "section_ref": index,
            "illustration": old.illustration if old else None,
            "direction_used": _direction(project, index),
        }
    )
    return SceneRedo(scene=scene, new_objects=[CustomObject.model_validate(o) for o in made])
