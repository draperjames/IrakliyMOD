"""The 2.59 firmware control matrix, in VALUE-encoder order.

A dash is an unassigned control. Only exposed settings belong in this matrix.
Layer names are physical buttons held while turning CTRL 1–3.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Page:
    title: str
    layers: tuple
    layout: str


def page(title, normal, shift="", *, remain="", roll="", layout="bottom"):
    layers = (("", normal), ("SHIFT", shift), ("REMAIN", remain), ("ROLL", roll))
    return Page(title, tuple((key, tuple(settings.split("|"))) for key, settings in layers if settings), layout)


def grain_page(title, normal):
    return page(
        title, normal, "SOURCE|SOURCE|SOURCE",
        remain="DEPTH|DEPTH|DEPTH", roll="RATE|RATE|RATE", layout="top",
    )


SAMPLE_SHAPING = (
    page("AMP", "ATTACK|HOLD|RELEASE"),
    page("FILTER", "CUTOFF|RESO|MORPH", "-|DRIVE|-"),
    page("FX", "DRIVE|CRUSH|VINYL", "TONE|ISOLAT|MIX"),
)
GRAINS = (
    grain_page("POSITION", "POS|MOTION|REVERSE"),
    grain_page("GRAIN", "SPREAD|DENSITY|SIZE"),
    grain_page("SHAPE", "SHAPE|RANDOM|STEREO"),
    *SAMPLE_SHAPING,
)
WANDER = (
    page("MOTION", "POS|SPEED|TURNS", layout="top"),
    page("MIX", "VOLUME|PAN|TONE", layout="top"),
    *SAMPLE_SHAPING,
)
KEYS = (
    page("SOUND", "START|LOOP P|END", "REVERSE|X-FADE|MODE"),
    page("AMP", "ATTACK|RELEASE|SPEED", "PAN|VOLUME|-"),
    page("FILTER", "CUTOFF|RESO|MORPH", "KEYTRK|DRIVE|-"),
    SAMPLE_SHAPING[2],
    page("LFO 1", "RATE|WAVE|FADE", "SYNC|POLAR|-"),
    page("LFO 2", "RATE|WAVE|FADE", "SYNC|POLAR|-"),
    page("MOD", "SOURCE|DEST|AMOUNT", "SLOT|-|-"),
)
KEYS_TOOLS = (
    page("SCALES", "SCALE|ROOT|-"),
    page("CHORD", "CHORD|INV|STRUM"),
    page("ARP", "MODE|RATE|GATE", "HOLD|-|-"),
)

SYNTH_SHARED = (
    page("FILTER", "CUTOFF|RESO|TYPE", "-|DRIVE|-"),
    page("F.ENV", "ATTACK|DECAY|AMOUNT"),
    page("AMP", "ATTACK|HOLD|RELEASE"),
    page("LFO 1", "RATE|WAVE|FADE"),
    page("LFO 2", "RATE|WAVE|FADE"),
    page("MOD", "SOURCE|DEST|AMOUNT"),
    page("EQ", "LOW|MID|HIGH", "LOW FREQ|MID FREQ|HIGH FREQ"),
    page("VOICE", "GLIDE|KEYTRK|LEVEL", "MODE|SPREAD|-"),
)
ANALOG = (
    page("OSC 1", "WAVE|SHAPE|OCTAVE"),
    page("OSC 2", "WAVE|SHAPE|PITCH", "-|DETUNE|-"),
    page("MIX", "OSC 1|OSC 2|NOISE", "FM|RING|-"),
    *SYNTH_SHARED,
    page("PRESET", "PRESET|GROUP|-"),
)
FM6 = (
    page("FM6", "PRESET|GROUP|LEVEL", "BANK FILE|-|-"),
    page("ALGO", "ALG|FEEDBACK|TONE"),
    page("OP", "RATIO|FINE|LEVEL", "OP|MODE|DETUNE"),
    page("ENV", "STAGE|RATE|LEVEL", "OP|VELO|K.RATE"),
    *SYNTH_SHARED,
)
SYNTH_TOOLS = (
    page("SCALES", "ROOT|SCALE|OCT"),
    page("ARP", "MODE|RATE|OCT"),
    page("CHORD", "TYPE|INV|VOICING", "STRUM|-|-"),
)
DRUMS = (
    page("KIT", "KIT|SOUND|LEVEL", "MASTER|CHOKE|-"),
    page("PITCH", "TUNE|SWEEP|S.TIME", "FINE|-|-"),
    page("FM", "ALGO|RATIO A|RATIO B", "FEEDBACK|-|-"),
    page("INDEX", "INDEX A|INDEX B|I.DEC"),
    page("NOISE", "LEVEL|FREQ|N.DEC", "COLOR|N>FM|CLICK"),
    page("FILTER", "TYPE|CUTOFF|RESO", "F.ENV|F.DEC|-"),
    page("AMP", "ATTACK|HOLD|DECAY", "VOLUME|-|-"),
    page("GLITCH", "DRIVE|CRUSH|RATE", "RATCH|R.TIME|CHAOS"),
    page("SYS", "M.CH|BOUNCE|-"),
)
DRUM_PATTERN = (
    page("LIVE", "HITS|ROTATE|LENGTH", "TEMPO|PROBABILITY|NUDGE", layout="pattern"),
    page("STEP", "-|-|-", "TEMPO|PROBABILITY|NUDGE", layout="pattern"),
)
SHIMMER = (
    page("DECAY", "DECAY|SHIMMER|MIX", layout="effect"),
    page("SIZE", "SIZE|SHIFT|SHIFT2", layout="effect"),
    page("DIFFUS", "DIFFUS|LOW CUT|HI CUT", layout="effect"),
    page("MOD", "MOD|PREDLY|FREEZE", layout="effect"),
    page("GLIDE", "GLIDE|TIME|-", layout="effect"),
)
CLOUD = (
    page("DECAY", "DECAY|MIX|SIZE", layout="effect"),
    page("MOD", "MOD|DIFFUS|PREDLY", layout="effect"),
    page("LOW CUT", "LOW CUT|HI CUT|FREEZE", layout="effect"),
)
FX_MOD = (
    page(
        "ISOLATOR FX MOD", "LOW DEPTH|MID DEPTH|HIGH DEPTH", "LOW WAVE|MID WAVE|HIGH WAVE",
        roll="LOW RATE|MID RATE|HIGH RATE", layout="fx-mod",
    ),
)
MIDI_CAPTURE = (
    page("MIDI CAPTURE", "-|-|-", "-|-|TEMPO", layout="capture"),
)
