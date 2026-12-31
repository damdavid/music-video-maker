import type { Action, Age, BackgroundPreset, Character, Scene, SceneCharacter, Storyboard, StyleSection, CameraMotion, CustomObject, Expression, FaceShape, Hair, Look, LyricAnimation, Outfit, Placement, Quality, Setting, Settings, Shot, StyleEffort, TimeOfDay, TransitionIn, TypographyStyle, VisualMode, Weather } from "../../shared/types";

// Must match the Literals in backend/app/models.py; `satisfies` flags values the types don't allow.
export const VISUAL_PRESETS = ["gradientFlow", "particleField", "spectrumRings", "geometricGrid", "tunnel", "waveformRibbon", "ripples", "halftoneBloom", "orbits"] as const satisfies readonly BackgroundPreset[];
export const CAMERA_MOTIONS = ["none", "slowZoom", "drift", "shake", "pulse", "handheld"] as const satisfies readonly CameraMotion[];
export const LYRIC_ANIMATIONS = ["karaoke", "pop", "typewriter", "kinetic", "inkStamp", "dotDissolve", "handwrite"] as const satisfies readonly LyricAnimation[];
export const TRANSITIONS = ["crossfade", "flash", "zoomThrough", "iris", "dive", "push", "whip", "wipe", "punch"] as const satisfies readonly TransitionIn[];
export const TYPOGRAPHY = ["bold", "elegant", "handwritten", "mono", "condensed"] as const satisfies readonly TypographyStyle[];
export const LOOKS = ["clean", "riso"] as const satisfies readonly Look[];
export const EFFORTS = ["low", "medium", "high", "xhigh", "max"] as const satisfies readonly StyleEffort[];

export const VISUAL_MODES = ["abstract", "scenes", "both"] as const satisfies readonly VisualMode[];
export const SETTINGS = ["road", "city", "field", "room", "shore", "forest", "void"] as const satisfies readonly Setting[];
export const TIMES = ["dawn", "day", "dusk", "night"] as const satisfies readonly TimeOfDay[];
export const WEATHERS = ["clear", "rain", "snow", "fog"] as const satisfies readonly Weather[];
export const ACTIONS = ["idle", "walk", "run", "sit", "wave", "look_up", "reach", "dance", "jump", "slump", "point", "lean", "cross_arms", "cheer"] as const satisfies readonly Action[];
export const EXPRESSIONS = ["neutral", "happy", "sad", "surprised", "calm", "determined"] as const satisfies readonly NonNullable<Expression>[];
export const PLACEMENTS = ["left", "center", "right"] as const satisfies readonly Placement[];
export const HAIRS = ["none", "buzz", "short", "frazzled", "long", "curly", "afro", "bun", "braid", "hat", "hood"] as const satisfies readonly Hair[];
export const OUTFITS = ["tee", "shirt", "coat", "dress", "skirt", "hoodie", "jacket", "suit", "sporty", "overalls", "robe", "armor", "BoM-robe", "BoM-open-robe", "BoM-striped-robe", "BoM-vest", "BoM-tunic", "BoM-jerkin", "BoM-tabard"] as const satisfies readonly Outfit[];
/** The colours these outfits have in the pictures they were made after: outer garment, the one beneath, and edges, belt and cord. */
export const OUTFIT_COLORS: Partial<Record<Outfit, { top: string; bottom: string; accent: string }>> = {
  "BoM-robe": { top: "#8d8455", bottom: "#6b6440", accent: "#c98a3c" },
  "BoM-open-robe": { top: "#a8708f", bottom: "#cf6440", accent: "#5fa3c0" },
  "BoM-striped-robe": { top: "#b3312a", bottom: "#efe8da", accent: "#1f4f4a" },
  "BoM-vest": { top: "#d99a55", bottom: "#c4584c", accent: "#2f7f8c" },
  "BoM-tunic": { top: "#9a3b28", bottom: "#5a3a22", accent: "#a9b594" },
  "BoM-jerkin": { top: "#b9803a", bottom: "#6fa9cc", accent: "#b8453c" },
  "BoM-tabard": { top: "#1f4a63", bottom: "#eee7d8", accent: "#d0a24a" },
};
export const HATS = ["cowboy", "beanie", "cap", "top_hat", "beret", "sun_hat", "helmet", "BoM-headscarf", "BoM-headband"] as const satisfies readonly NonNullable<Character["hat"]>[];
export const ACCESSORIES = ["glasses", "rectangular_glasses", "sunglasses", "scarf", "headphones", "backpack"] as const satisfies readonly NonNullable<Character["accessories"]>[number][];
export const GRADES = ["none", "warm", "cool", "faded", "noir", "vivid", "dream"] as const satisfies readonly NonNullable<StyleSection["grade"]>[];
/** What the people behind can wear, do and look at; must match the `Crowd…` choices in backend/app/models.py. */
export const CROWD_ACTIONS = ["idle", "walk", "run", "sit", "dance", "cheer", "jump", "wave", "cross_arms", "point", "look_up", "slump"] as const satisfies readonly NonNullable<Scene["crowd_action"]>[];
export const CROWD_COLORS = ["muted", "earthy", "dark", "pale", "warm", "cool", "bright"] as const satisfies readonly NonNullable<Scene["crowd_colors"]>[];
export const CROWD_ATTENTION = ["lead", "camera", "own"] as const satisfies readonly NonNullable<Scene["crowd_attention"]>[];
/** Pictures that can pop up beside the lead at a lyric line; must match `Symbol` in backend/app/models.py. */
export const SYMBOLS = ["heart", "star", "rose", "key", "door", "moon", "bird", "clock"] as const satisfies readonly NonNullable<NonNullable<Storyboard["cues"]>[number]["symbol"]>[];
/** Ways two characters can touch; must match `ContactKind` in backend/app/models.py. */
export const CONTACTS = ["hug", "hold_hands", "high_five", "arm_around"] as const satisfies readonly NonNullable<SceneCharacter["contact"]>["kind"][];
export const GENDERS = ["male", "female"] as const;
/** What a character can carry; must match `Held` in backend/app/models.py. */
export const HELD = ["umbrella", "suitcase", "microphone", "flowers", "lantern", "book", "guitar", "phone", "flag", "balloon", "cup", "sword", "shield"] as const satisfies readonly NonNullable<SceneCharacter["holding"]>[];

/** For characters made before gender was a choice: a guess from hair and outfit, shown in the editor so it can be changed. */
export const legacyGender = (hair: Hair | undefined, outfit: Outfit | undefined): (typeof GENDERS)[number] =>
  outfit === "dress" || hair === "long" || hair === "bun" ? "female" : "male";
export const PROP_KINDS = ["lamp", "bench", "tree", "house", "suitcase", "campfire", "fence", "signpost"] as const;
export const ILLUSTRATIONS = ["library", "freeform"] as const;
export const OBJECT_SIZES = ["small", "medium", "large"] as const satisfies readonly NonNullable<CustomObject["size"]>[];

// For the realistic renderer.
export const AGES = ["young", "middle", "old"] as const satisfies readonly Age[];
/** Face settings, with what the two ends of each mean; must match `FaceShape` in backend/app/models.py. */
export const FACE = [
  ["width", "Face", "narrow", "full"],
  ["jaw", "Jaw", "pointed", "square"],
  ["nose_width", "Nose width", "narrow", "wide"],
  ["nose_length", "Nose length", "short", "long"],
  ["eyes", "Eyes", "small", "large"],
  ["lips", "Lips", "thin", "full"],
  ["cheekbones", "Cheekbones", "flat", "high"],
  ["brow", "Brow", "low", "high"],
  ["chin", "Chin", "small", "strong"],
  ["ears", "Ears", "small", "large"],
] as const satisfies readonly (readonly [keyof FaceShape, string, string, string])[];
/** Looks only a film shows; must match backend/app/models.py. */
export const ANCESTRIES = ["european", "african", "east_asian", "mixed"] as const satisfies readonly NonNullable<Character["ancestry"]>[];
export const EYE_COLORS = ["brown", "dark_brown", "amber", "hazel", "green", "blue", "gray"] as const satisfies readonly NonNullable<Character["eye_color"]>[];
export const FACIAL_HAIR = ["none", "stubble", "mustache", "goatee", "beard", "full_beard"] as const satisfies readonly NonNullable<Character["facial_hair"]>[];
export const MAKEUP = ["none", "natural", "evening", "dramatic"] as const satisfies readonly NonNullable<Character["makeup"]>[];
export const MANNERS = ["tender", "joyful", "confident", "weary", "restless"] as const satisfies readonly NonNullable<SceneCharacter["manner"]>[];
export const LIGHTINGS = ["natural", "golden", "moody", "silhouette", "neon", "stage"] as const;
export const SHOT_SIZES = ["wide", "full", "medium", "close", "extreme_close"] as const satisfies readonly NonNullable<Shot["size"]>[];
export const SHOT_ANGLES = ["eye", "low", "high", "profile", "behind", "over_shoulder"] as const satisfies readonly NonNullable<Shot["angle"]>[];
export const SHOT_MOVES = ["static", "push_in", "pull_out", "orbit", "track", "crane", "handheld"] as const satisfies readonly NonNullable<Shot["move"]>[];
export const MAX_SHOTS = 8;

/** What each renderer is, in the words the editor uses for it. */
export const RENDERERS: { id: NonNullable<Settings["renderer"]>; name: string; about: string }[] = [
  { id: "blender", name: "Realistic film", about: "Lifelike people with motion-captured movement in real photographed places. Renders slowly." },
  { id: "remotion", name: "Drawn animation", about: "Flat 2D scenes or abstract visuals, with a live preview." },
  { id: "slideshow", name: "Slideshow", about: "Your own pictures behind the lyrics, cut to the beat." },
];
export const QUALITIES: { id: Quality; name: string; about: string }[] = [
  { id: "fast", name: "Draft", about: "Fastest, at 24 frames a second: for checking shots and timing" },
  { id: "standard", name: "Standard", about: "The normal choice" },
  { id: "film", name: "Film", about: "Traced light: best skin and shadows, many times slower" },
];

/** A vocabulary word as people read it: "push_in" and "pushIn" both become "push in". */
export const words = (v: string) => v.startsWith("BoM-") ? v : v.replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase();
