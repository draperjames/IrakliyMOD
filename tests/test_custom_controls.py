"""End-to-end tests of the custom controls, using the real APP1 and DM-404."""

from collections import deque
from contextlib import contextmanager
from math import sqrt
from struct import iter_unpack
from threading import Lock
from time import monotonic, sleep

import pytest

import pages


GROUPS = {
    "grains": pages.GRAINS,
    "wander": pages.WANDER,
    "keys": pages.KEYS,
    "keys-tools": pages.KEYS_TOOLS,
    "analog": pages.ANALOG,
    "analog-tools": pages.SYNTH_TOOLS,
    "fm6": pages.FM6,
    "fm6-tools": pages.SYNTH_TOOLS,
    "drums": pages.DRUMS,
    "drum-pattern": pages.DRUM_PATTERN,
    "shimmer": pages.SHIMMER,
    "cloud": pages.CLOUD,
    "fx-mod": pages.FX_MOD,
    "midi-capture": pages.MIDI_CAPTURE,
}
KNOB_TRAVEL = (0, 2048, 4095, 2048, 0)
PICKUP_TRAVEL = (0, 1024, 2048, 3072, 4095, 3072, 2048, 1024, 0)
# OLED glyphs for "3/3" in the top-right corner of the firmware's MFX picker.
MFX_PAGE_3 = bytes.fromhex("0000c2602290442024902890c860")
# Seven rows of the title in the top-left four OLED bytes.
KEYS_SOUND_TITLE = bytes.fromhex("399297004252d4803252b4800a5294800a529480718c970000000000")
KEYS_SCALES_TITLE = bytes.fromhex("39cc879c42128420321e87180a1284040a12840471d2f7b800000000")


def pixels(frame, bounds):
    """Take a monochrome OLED crop and normalize the active-field inversion."""
    x0, y0, x1, y1 = bounds
    bits = tuple(
        bool(frame[y * 16 + x // 8] & (128 >> (x % 8)))
        for y in range(y0, y1)
        for x in range(x0, x1)
    )
    if sum(bits) > len(bits) / 2:
        return tuple(not bit for bit in bits)
    return bits


def setting_bounds(page, knob, modifier):
    x0, x1 = ((3, 40), (46, 83), (89, 125))[knob - 1]
    if page.layout == "top":
        return x0, 0, x1, 13
    if page.layout == "fx-mod":
        top = 9 + (knob - 1) * 18
        return 0, top + 5, 31, min(top + 19, 64)
    if page.layout == "pattern":
        return 17, 22, 111, 42
    if page.layout == "effect":
        return x0, 15, x1, 38
    if page.layout == "capture":
        if modifier == "SHIFT":
            return 0, 55, 62, 64
        return ((0, 55, 128, 64), (44, 0, 84, 7), (104, 0, 128, 7))[knob - 1]
    return x0, 54, x1, 63


def page_signature(frame, page):
    if page.layout in {"top", "effect", "fx-mod"}:
        return pixels(frame, (0, 0, 128, 7))
    return pixels(frame, (0, 0, 46, 8)) + pixels(frame, (0, 44, 128, 51))


@contextmanager
def holding(unit, button):
    if button:
        unit.hold(button)
        unit.wait(0.13)
    try:
        yield
    finally:
        if button:
            unit.release(button)
            unit.wait(0.16)


def chord(unit, button, key):
    with holding(unit, button):
        unit.press(key, settle=0.17)
    unit.wait(0.24)


def import_samples(unit, *, file_number=1, pad="PAD1"):
    """Import a synthetic SD sample into a pad through the stock UI."""
    unit.press_with_shift("PAD14")
    unit.press("VALUE")
    unit.press("VALUE")
    for _ in range(file_number):  # The list starts on the parent folder.
        unit.turn(1)
    unit.press(pad)
    unit.press("VALUE", settle=4.0)
    for _ in range(3):
        unit.press("EXIT", settle=0.2)
    assert unit.wait_for_main(timeout=6, quiet=0.35), "Sample import did not return to the main screen"
    unit.press(pad, settle=0.12)


def select_mfx(unit, pad):
    with holding(unit, "MFX"):
        for _ in range(24):
            frame = unit.frame
            if b"".join(frame[row * 16 + 14:row * 16 + 16] for row in range(4, 11)) == MFX_PAGE_3:
                break
            unit.turn(3, settle=0.19)
        else:
            pytest.fail("MFX picker did not reach page 3")
        unit.press(pad, settle=0.35)
    unit.wait(0.35)


def wait_for_keys_title(unit, title):
    deadline = monotonic() + 2
    while monotonic() < deadline:
        frame = unit.frame
        if b"".join(frame[row * 16:row * 16 + 4] for row in range(7)) == title:
            return True
        unit.wait(0.025)
    return False


def open_keys(unit, tools):
    for attempt in range(2):
        unit.press_with_shift("PAD4")
        if wait_for_keys_title(unit, KEYS_SOUND_TITLE):
            if not tools:
                return
            unit.press("VALUE")
            if wait_for_keys_title(unit, KEYS_SCALES_TITLE):
                return

        if attempt == 0:
            # Re-enter from Main if a key event led to the sample editor.
            unit.press("EXIT", settle=0.2)
            assert unit.wait_for_main(timeout=6, quiet=0.35), "KEYS entry did not return to Main"
            unit.press("PAD1", settle=0.24)
    pytest.fail(f"Could not open {'KEYS SCALES' if tools else 'KEYS SOUND'}")


def open_group(unit, group):
    if group in {"grains", "wander", "keys", "keys-tools", "midi-capture"}:
        import_samples(unit)
    if group in {"grains", "wander"}:
        unit.press_with_shift("MARK")
        if group == "wander":
            unit.press_with_shift("MARK")
    elif group in {"keys", "keys-tools"}:
        open_keys(unit, tools=group == "keys-tools")
    elif group in {"analog", "analog-tools", "fm6", "fm6-tools", "drums", "drum-pattern"}:
        count = 3 if group in {"drums", "drum-pattern"} else 2 if group.startswith("fm6") else 1
        for _ in range(count):
            unit.press_with_shift("RECORD SETTING")
        if group in {"drums", "drum-pattern"}:
            unit.press("PAD1", settle=0.2)
        if group == "drum-pattern":
            unit.press("PATTERN EDIT")
            unit.press("REC", settle=0.35)
            unit.press("PAD1", settle=0.5)
            unit.press("REC", settle=0.4)
    elif group in {"shimmer", "cloud"}:
        select_mfx(unit, "PAD13" if group == "shimmer" else "PAD14")
    elif group == "fx-mod":
        chord(unit, "RECORD SETTING", "ISOLATOR")
    elif group == "midi-capture":
        unit.press("PAD2", settle=0.1)
        unit.press("PAD1", settle=0.1)
        chord(unit, "RECORD SETTING", "MARK")
    if group.endswith("-tools") and group != "keys-tools":
        unit.press("VALUE")


def sweep_knob(unit, knob, modifier, *, positions=KNOB_TRAVEL, ramp=False):
    frames = []
    control = f"CTRL{knob}"
    previous = positions[0]
    with holding(unit, modifier):
        for position in positions:
            if ramp:
                # Gradual motion crosses narrow soft-takeover thresholds between snapshots.
                step = 80 if position >= previous else -80
                for intermediate in range(previous, position, step):
                    unit.set_knob(control, intermediate)
                    unit.wait(0.018)
            unit.set_knob(control, position)
            previous = position
            unit.wait(0.22)
            frames.append(unit.frame)
    return frames


def response_counts(frames, bounds):
    values = [pixels(frame, bounds) for frame in frames]
    pivot = len(values) // 2
    return len(set(values[:pivot + 1])), len(set(values[pivot:]))


def check_control(unit, group, page, modifier, knob, parameter, frame_png, tmp_path):
    """Require an outbound and inbound change in that knob's own value field."""
    pickup = group == "keys" and page.title in {"SOUND", "FILTER"}
    positions = PICKUP_TRAVEL if pickup else KNOB_TRAVEL
    bounds = setting_bounds(page, knob, modifier)
    # The waveform pages report and apply base knob changes to an active voice.
    with holding(unit, "PAD3" if page.layout == "top" else ""):
        frames = sweep_knob(unit, knob, modifier, positions=positions)
        outward, inward = response_counts(frames, bounds)
        if min(outward, inward) == 1:
            frames = sweep_knob(unit, knob, modifier, ramp=True)
            outward, inward = response_counts(frames, bounds)
    if min(outward, inward) > 1:
        return None

    prefix = f"{modifier} + " if modifier else ""
    stem = f"{page.title}-{modifier or 'plain'}-ctrl{knob}"
    for name, index in (("min", 0), ("max", len(frames) // 2), ("return", -1)):
        (tmp_path / f"{stem}-{name}.png").write_bytes(frame_png(frames[index]))
    return (
        f"{group} / {page.title} / {prefix}CTRL {knob} ({parameter}): "
        f"{outward} distinct outbound reading(s), {inward} distinct return reading(s)"
    )


def prepare_page(unit, group, index):
    if group == "fm6" and index == 0:
        # Load an SD bank so GROUP has both BANK and CARD to select.
        sweep_knob(unit, 1, "SHIFT", positions=(0, 1024, 2048))
        unit.wait(1.0)


@pytest.mark.parametrize("group", GROUPS, ids=GROUPS)
def test_custom_page_knobs(group, boot_unit, emulator_api, tmp_path):
    failures = []
    seen = set()
    with boot_unit() as unit:
        main = unit.frame
        open_group(unit, group)
        assert unit.frame != main, f"{group}: entry sequence stayed on the Main screen"
        for index, page in enumerate(GROUPS[group]):
            if index:
                before = page_signature(unit.frame, GROUPS[group][index - 1])
                if group in {"drum-pattern", "shimmer", "cloud", "fx-mod"}:
                    unit.press("VALUE")
                else:
                    unit.turn(1, settle=0.65)
                    if page.layout == GROUPS[group][index - 1].layout and page_signature(unit.frame, page) == before:
                        unit.turn(1, settle=0.65)
            signature = page_signature(unit.frame, page)
            assert signature not in seen, f"{group} / {page.title}: VALUE did not reach a distinct page"
            seen.add(signature)
            unit.save_screen(tmp_path / f"{index + 1:02}-{page.title.replace('/', '-')}.png")
            prepare_page(unit, group, index)
            for modifier, settings in page.layers:
                if group == "keys" and page.title == "SOUND" and modifier == "SHIFT":
                    # LOOP P was swept back to ONCE. X-FADE requires a loop point.
                    sweep_knob(unit, 2, "", positions=(0, 1024, 2048, 3072))
                if group == "fx-mod" and modifier == "SHIFT":
                    for knob, parameter in enumerate(settings, start=1):
                        if parameter != "-":
                            unit.set_knob(f"CTRL{knob}", 2048)
                            unit.wait(0.22)
                for knob, parameter in enumerate(settings, start=1):
                    if parameter != "-":
                        failure = check_control(unit, group, page, modifier, knob, parameter, emulator_api.frame_png, tmp_path)
                        if failure:
                            failures.append(failure)
        if group == "midi-capture":
            before = pixels(unit.frame, (44, 0, 84, 7))
            unit.turn(1)
            assert pixels(unit.frame, (44, 0, 84, 7)) != before, "VALUE did not change the capture length"
            unit.turn(-1)
            assert pixels(unit.frame, (44, 0, 84, 7)) == before, "VALUE did not restore the capture length"
        if failures:
            pytest.fail("\n".join(failures) + f"\nScreens: {tmp_path}", pytrace=False)


class Audio:
    def __init__(self):
        self.blocks = deque(maxlen=256)
        self.lock = Lock()

    def push(self, pcm):
        with self.lock:
            self.blocks.append(pcm)

    def rms(self, seconds=0.35):
        with self.lock:
            self.blocks.clear()
        sleep(seconds)
        with self.lock:
            pcm = b"".join(self.blocks)
        assert len(pcm) >= 4800 * 4, f"Only {len(pcm)} bytes of PCM were captured"
        energy = [left * left + right * right for left, right in iter_unpack("<hh", pcm)]
        return sqrt(sum(energy) / (2 * len(energy)))


def test_fm6_level_changes_held_note_audio(boot_unit):
    audio = Audio()
    with boot_unit(audio.push) as unit:
        open_group(unit, "fm6")
        with holding(unit, "PAD9"):
            levels = []
            for position in (4095, 0, 4095):
                unit.set_knob("CTRL3", position)
                unit.wait(0.18)
                levels.append(audio.rms())
        loud, quiet, restored = levels
        assert min(loud, restored) > 100, f"FM6 produced insufficient audio at maximum LEVEL: {levels}"
        assert quiet < min(loud, restored) / 2, f"FM6 LEVEL did not attenuate the held note: {levels}"
