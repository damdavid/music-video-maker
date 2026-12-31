"""A cast member made to resemble the person in a photo: Claude looks at it once and picks from the choices the renderers have.

The result is a likeness in broad strokes (hair, colouring, clothes, the proportions of the face), never the person's actual face,
and the photo itself is not stored.
"""

import anthropic
from pydantic import BaseModel, Field

from app.models import Character, FaceShape
from app.storyboard import ACCESSORIES, AGES, EYE_COLORS, FACIAL_HAIR, GENDERS, HATS, MAKEUP, OUTFITS, FilmCharacter, _cast
from app.style_plan import _call_json, _clamp

# The editor shrinks photos before sending them, so this only stops something that didn't come from it.
MAX_BYTES = 5 * 1024 * 1024
HAIR = ("none", "buzz", "short", "frazzled", "long", "curly", "afro", "bun", "braid")

SYSTEM = f"""You turn a photo into a character for a music video. The renderer can't copy a face: it builds a new figure from a \
few settings, and you choose the settings that come closest to how the person in the photo looks.

- Describe only what can be seen. Don't say or guess who the person is, even if you recognise them or the photo has a name in it; leave the name empty.
- If there are several people, use the most prominent one. If there is no person whose looks can be made out, set person_visible to false and leave out the rest.
- gender: {", ".join(GENDERS)}; this only picks the body and clothes the figure is built on, so choose the one closer to how they look.
- age: {", ".join(AGES)} (young up to about 35, middle to about 60).
- hair: {", ".join(HAIR)} (none is bald or shaved; buzz is cropped to a few millimetres; short is above the shoulders; frazzled is short with an unkempt, tousled top; curly is longer hair in curls; bun is any hair tied up or back).
- outfit: {", ".join(OUTFITS)}. Take the closest to what they wear; tee when it can't be seen.
- hat: {", ".join(HATS)}, only if they wear one. accessories: {", ".join(ACCESSORIES)}, at most 2, only if they wear them ("glasses" are round, "rectangular_glasses" have square or rectangular frames).
- build is height: leave it at 1 unless the photo really shows they are tall or short. weight (-1 slim to 1 heavy) and muscle (0 to 1): only if \
their build can be seen; most people are within -0.4 to 0.4 and below 0.5.
- eye_color: {", ".join(EYE_COLORS)}, only if it can be made out. freckles: 0 to 1, only if they have them. facial_hair: {", ".join(FACIAL_HAIR)}. \
makeup: {", ".join(MAKEUP)}, only if it is plain to see. Leave ancestry out: the skin colour and the face settings carry the likeness.
- colors: hex. body is their skin as it would look in neutral daylight, so correct for the photo's light, filter and shadows; hair their \
hair (greying or dyed as seen); top and bottom their clothes, with something that goes with the top if the bottom can't be seen; accent a \
colour from their clothes or accessories.
- face: each value from -1 to 1 against an average adult face of that gender, 0 being average. Allow for the lens, the angle and the \
expression (a smile widens the mouth, a close wide-angle photo enlarges the nose). Most people are within -0.6 to 0.6; use the ends only for \
a feature that stands out.
- description: one neutral sentence on their looks and clothes for the artist, including what the settings can't show, such as a scar or a tattoo. Nothing about \
origin, health, character or anything else a photo doesn't show."""


class NoPerson(ValueError):
    pass


class LooseFace(BaseModel):
    width: float = Field(default=0, description="Narrow (-1) to wide or full (1)")
    jaw: float = Field(default=0, description="Narrow, pointed chin (-1) to broad, square jaw (1)")
    nose_width: float = Field(default=0, description="Narrow (-1) to wide (1)")
    nose_length: float = Field(default=0, description="Short (-1) to long (1)")
    eyes: float = Field(default=0, description="Small (-1) to large (1)")
    lips: float = Field(default=0, description="Thin (-1) to full (1)")
    cheekbones: float = Field(default=0, description="Flat (-1) to high (1)")
    brow: float = Field(default=0, description="Low and heavy (-1) to high (1)")
    chin: float = Field(default=0, description="Small (-1) to strong (1)")
    ears: float = Field(default=0, description="Small and close (-1) to large (1)")


class Portrait(BaseModel):
    person_visible: bool = True
    character: FilmCharacter | None = Field(default=None, description='Use the id "person"')
    face: LooseFace = Field(default_factory=LooseFace)


def character_from_photo(photo: bytes, media_type: str, client: anthropic.Anthropic) -> Character:
    seen = _call_json(client, "Make a character from the person in this photo.", Portrait, "medium", system=SYSTEM, max_tokens=8000, picture=(media_type, photo))
    if not seen.person_visible or seen.character is None:
        raise NoPerson("Claude couldn't make out a person in this photo; try one where the face is clear")
    (made,) = _cast([seen.character])
    face = FaceShape(**{k: _clamp(v, -1, 1) for k, v in seen.face.model_dump().items()})
    # Kept by default: they were chosen by hand, so planning the scenes must not replace them.
    return Character.model_validate({**made, "id": "person", "name": "", "face": face, "ancestry": None, "keep": True})
