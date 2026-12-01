"""Exercise the 2.66 beta candidate through real pad, ADC, and PCM paths."""

from array import array
from cmath import exp
from hashlib import sha256
from math import pi, sin, sqrt
from statistics import median
import struct
import subprocess
import sys
import time
from typing import NamedTuple
import wave

import pytest

from panel import import_samples, pixels
from tools.make_grains_response import make_grains_response, RELEASE_SHA256


RATE = 48000
GRAINS_STATE = 0x83FFC084
POS_MASK = 0x7F
CTRL1_ADC = 0x8024694C
LOW_TONE, HIGH_TONE = 375, 1500
POS_LOW, POS_HIGH = 680, 3400
GRAIN_LENGTH = 0x3C
GRAIN_ACTIVE = 0x40
GRAIN_STRIDE = 0x20


@pytest.fixture(scope="session")
def release_image(firmware):
    if sha256(firmware).hexdigest() != RELEASE_SHA256:
        pytest.fail("The Grains A/B requires the exact upstream IrakliyMOD 2.66 APP1.", pytrace=False)
    return firmware


@pytest.fixture(scope="session")
def response_image(release_image, emulator_api):
    return make_grains_response(release_image)


@pytest.fixture(scope="session")
def split_tone_card(emulator_api, tmp_path_factory):
    directory = tmp_path_factory.mktemp("grains-tones")
    sample = directory / "TONE01.WAV"
    card = directory / "card.img"
    with wave.open(str(sample), "wb") as output:
        output.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        for frequency in (LOW_TONE, HIGH_TONE):
            cycle_length = RATE // frequency
            cycle = bytearray()
            for n in range(cycle_length):
                amplitude = round(11500 * sin(2 * pi * n / cycle_length))
                cycle.extend(struct.pack("<hh", amplitude, amplitude))
            output.writeframes(cycle * (2 * frequency))
    fatimg = str(emulator_api.find_fatimg())
    subprocess.run(
        [fatimg, "create", str(card), "128", "fat32", "part", "TEST", "IMPORT"],
        capture_output=True, check=True,
    )
    subprocess.run([fatimg, "add", str(card), str(sample), "/IMPORT"],
                   capture_output=True, check=True)
    return card


@pytest.fixture
def pcm_emulator(emulator_api):
    class PcmEmulator(emulator_api.Emulator):
        packets = None

        def _deliver_audio(self, payload):
            if self.packets is not None:
                self.packets.append((self.audio_frames, payload))

    return PcmEmulator


def wait_audio(unit, seconds):
    goal = unit.audio_frames + round(RATE * seconds)
    deadline = time.monotonic() + max(6, seconds * 10)
    while unit.audio_frames < goal:
        assert time.monotonic() < deadline, "DM-404 stopped delivering audio"
        time.sleep(0.003)


def sweep(unit, control, before, after, interval=0.022):
    step = 110 if after > before else -110
    for value in (*range(before, after, step), after):
        unit.set_knob(control, value)
        unit.wait(interval)


def open_grains(unit):
    import_samples(unit)
    unit.press_with_shift("MARK")
    unit.hold("PAD3")
    unit.wait(0.35)
    state = unit.read_u32(GRAINS_STATE)
    assert state and unit.read_u32(state + 0x14), "Grains failed to load the test sample"
    return state


def pos(unit, state):
    return unit.read_u32(state + 4) & POS_MASK


def raw_pos(unit):
    return unit.read_u32(CTRL1_ADC) & POS_MASK


def test_relative_pos_anchors_to_page_and_note_pad(boot_unit, response_image):
    with boot_unit(image=response_image) as unit:
        state = open_grains(unit)
        unit.turn(1)
        sweep(unit, "CTRL1", 2048, 3150)
        unit.wait(0.28)
        before = pos(unit, state)
        assert 14 <= before <= 18
        unit.turn(-1)
        assert pos(unit, state) == before
        physical = raw_pos(unit)
        sweep(unit, "CTRL1", 3150, 3280)
        unit.wait(0.22)
        delta = raw_pos(unit) - physical
        assert 1 <= delta <= 8
        assert 1 <= pos(unit, state) - before <= delta + 4

        # Pad 6 selects another slice while CTRL 1 stays above its POS.
        unit.release("PAD3")
        unit.hold("PAD6")
        unit.wait(0.4)
        selected = pos(unit, state)
        assert 38 <= selected <= 43
        sweep(unit, "CTRL1", 3280, 3370)
        unit.wait(0.2)
        assert selected < pos(unit, state) <= selected + 8

        sweep(unit, "CTRL1", 3370, 4095)
        unit.wait(0.2)
        assert pos(unit, state) == 127
        sweep(unit, "CTRL1", 4095, 0)
        unit.wait(0.24)
        assert pos(unit, state) == 0
        unit.release("PAD6")


def left_channel(packets):
    assert packets, "No DM-404 PCM captured"
    first = packets[0][0] - len(packets[0][1]) // 4
    last = first
    samples = array("h")
    for frame, payload in packets:
        assert frame - len(payload) // 4 == last, "DM-404 capture skipped samples"
        last = frame
        samples.frombytes(payload)
    if sys.byteorder != "little":
        samples.byteswap()
    return first, samples[::2]


def audio_windows(packets, event, width):
    first, pcm = left_channel(packets)
    for index in range(0, len(pcm) - width + 1, width):
        window = pcm[index:index + width]
        ms = (first + index + width / 2 - event) * 1000 / RATE
        yield ms, window


def onset(unit):
    wait_audio(unit, 0.65)  # Let the previous note's 640 ms grains decay.
    unit.packets = packets = []
    wait_audio(unit, 0.12)
    event = unit.audio_frames
    unit.hold("PAD3")
    wait_audio(unit, 0.36)
    unit.release("PAD3")
    unit.packets = None
    levels = [(ms, sqrt(sum(sample * sample for sample in window) / len(window)))
              for ms, window in audio_windows(packets, event, 240)]
    silence = max(rms for ms, rms in levels if -90 <= ms <= -20)
    sustained = median(rms for ms, rms in levels if 185 <= ms <= 315)
    threshold = max(30, silence * 3, sustained * 0.15)
    assert sustained > threshold, f"Expected a sustained grain, got {sustained:.1f} RMS"
    return next(ms for (ms, rms), (_, following) in zip(levels, levels[1:])
                if ms >= 0 and min(rms, following) >= threshold)


def spectrum_windows(packets, event):
    width = 512
    bases = tuple(tuple(exp(-2j * pi * f * n / RATE) for n in range(width))
                  for f in (LOW_TONE, HIGH_TONE))
    for ms, window in audio_windows(packets, event, width):
        low, high = (abs(sum(value * basis for value, basis in zip(window, weights))) ** 2
                     for weights in bases)
        rms = sqrt(sum(sample * sample for sample in window) / width)
        yield ms, high / (low + high) if low + high else 0.5, rms


def measure_pos_move(unit, before, after):
    unit.packets = packets = []
    wait_audio(unit, 0.26)
    event = unit.audio_frames
    unit.set_knob("CTRL1", after)
    wait_audio(unit, 0.75)
    unit.packets = None
    windows = list(spectrum_windows(packets, event))
    initial = [(ratio, level) for ms, ratio, level in windows
               if -210 <= ms <= -20]
    settled = [(ratio, level) for ms, ratio, level in windows if 600 <= ms <= 710]
    old_ratio = median(ratio for ratio, _ in initial)
    new_ratio = median(ratio for ratio, _ in settled)
    if after > before:
        assert old_ratio < 0.15 and new_ratio > 0.85, (old_ratio, new_ratio)
    else:
        assert old_ratio > 0.85 and new_ratio < 0.15, (old_ratio, new_ratio)
    rms_floor = 0.12 * min(median(level for _, level in initial),
                           median(level for _, level in settled))
    # Use the end of the last audible off-target window. This catches a
    # low-density cloud that briefly crosses and later brings the old sound back.
    unsettled = [ms for ms, ratio, level in windows if 0 <= ms <= 600 and
                 abs(ratio - new_ratio) > 0.12 and level >= rms_floor]
    return max(unsettled, default=0) + 1000 * 512 / RATE


def select_long_size(unit):
    unit.turn(1)
    sweep(unit, "CTRL2", 2048, 4095)
    sweep(unit, "CTRL2", 4095, 0)
    sweep(unit, "CTRL3", 2048, 0)
    sweep(unit, "CTRL3", 0, 4095)
    wait_audio(unit, 0.70)


def verify_long_grains(unit, state):
    durations = [
        unit.read_u32(state + GRAIN_LENGTH + voice * GRAIN_STRIDE)
        for voice in range(8)
        if unit.read_u32(state + GRAIN_ACTIVE + voice * GRAIN_STRIDE)
    ]
    assert durations and min(durations) >= 0.57 * RATE, durations


def verify_manual_move_during_glide(unit, state):
    unit.packets = packets = []
    wait_audio(unit, 0.25)
    unit.hold("PAD14")  # Leave PAD3 held so the release's note glide engages.
    wait_audio(unit, 0.04)
    extension = unit.read_u32(state + 0x10)
    remaining_address = state + extension + 0x1044
    remaining = unit.read_u32(remaining_address)
    before = pos(unit, state)
    assert remaining > RATE * 0.10, "Expected a legato position glide"
    assert 101 <= before <= 105

    # The firmware filters ADC motion before accepting it. Measure the glide
    # takeover from the accepted edit while the original glide could still run.
    deadline = unit.audio_frames + remaining - round(RATE * 0.030)
    wall_deadline = time.monotonic() + 2
    unit.set_knob("CTRL1", 1350)
    while pos(unit, state) == before:
        assert unit.audio_frames < deadline and time.monotonic() < wall_deadline, (
            "POS was not edited before the glide could finish"
        )
        unit.wait(0.005)
    accepted = unit.audio_frames
    wait_audio(unit, 0.015)
    assert unit.read_u32(remaining_address) == 0, "Manual POS left the original glide running"
    wait_audio(unit, 0.105)
    unit.packets = None
    assert 1 <= pos(unit, state) - before <= 8
    destination = median(ratio for ms, ratio, _ in spectrum_windows(packets, accepted)
                         if 30 <= ms <= 100)
    assert destination > 0.85, "The edited POS did not reach the destination audio"
    unit.release("PAD14")


@pytest.mark.parametrize("candidate", (False, True), ids=("release", "candidate"))
def test_long_grain_audio_response(candidate, boot_unit, release_image, response_image,
                                   pcm_emulator, split_tone_card):
    image = response_image if candidate else release_image
    with boot_unit(lambda _: None, image=image, media=split_tone_card,
                   emulator_type=pcm_emulator) as unit:
        state = open_grains(unit)
        select_long_size(unit)
        verify_long_grains(unit, state)
        unit.release("PAD3")
        latencies = [onset(unit) for _ in range(5)]
        print(f"Long-grain note-on (ms): {latencies}")

        unit.hold("PAD3")
        # Traverse both stops so relative takeover reaches actual zero spread.
        sweep(unit, "CTRL1", 0, 4095)
        unit.wait(0.25)
        sweep(unit, "CTRL1", 4095, 0)
        unit.wait(0.25)
        assert cloud_settings(unit, state)[0] == 0
        unit.turn(-1)
        sweep(unit, "CTRL1", 0, 4095)
        unit.wait(0.24)
        assert pos(unit, state) >= 124
        sweep(unit, "CTRL1", 4095, 0)
        unit.wait(0.24)
        assert pos(unit, state) == 0
        sweep(unit, "CTRL1", 0, POS_LOW)
        wait_audio(unit, 0.73)
        assert 15 <= pos(unit, state) <= 27
        up = measure_pos_move(unit, POS_LOW, POS_HIGH)
        assert pos(unit, state) >= 100
        down = measure_pos_move(unit, POS_HIGH, POS_LOW)
        assert pos(unit, state) <= 27
        print(f"POS audio settled after knob move (ms): up={up:.1f}, down={down:.1f}")
        verify_long_grains(unit, state)

        if candidate:
            assert median(latencies) < 50, latencies
            assert max(up, down) < 150, (up, down)
            verify_manual_move_during_glide(unit, state)
        else:
            assert median(latencies) > 65, latencies
            assert max(up, down) > 155, (up, down)
        unit.release("PAD3")


CLOUD_CONTROLS = ("CTRL1", "CTRL2", "CTRL3")


def cloud_settings(unit, state):
    grains = unit.read_u32(state + 4)
    spread = unit.read_u32(state + 0x2AC) & POS_MASK
    return spread, (grains >> 14) & POS_MASK, (grains >> 7) & POS_MASK


def shape_settings(unit, state):
    packed = unit.read_u32(state + 0x170)
    return tuple((packed >> shift) & POS_MASK for shift in (0, 7, 14))


@pytest.mark.parametrize("page", ("grain", "shape"))
@pytest.mark.parametrize("candidate", (False, True), ids=("release", "candidate"))
def test_page_controls_take_over_away_from_stored_values(candidate, page, boot_unit,
                                                         release_image, response_image):
    with boot_unit(image=response_image if candidate else release_image) as unit:
        state = open_grains(unit)
        read_settings = cloud_settings
        start = 0
        if page == "shape":
            unit.turn(1)
            unit.turn(1)
            # Stereo starts at its upper stop. Put all three settings at
            # midrange before staging mismatched knob positions off-page.
            for knob in CLOUD_CONTROLS:
                sweep(unit, knob, 0, 4095)
                unit.wait(0.22)
                sweep(unit, knob, 4095, 2048)
                unit.wait(0.22)
            unit.turn(-1)
            read_settings = shape_settings
            start = 2048
        physical = (3150, 3200, 3250) if page == "shape" else (3150, 3650, 3400)
        for knob, target in zip(CLOUD_CONTROLS, physical):
            sweep(unit, knob, start, target)
        unit.wait(0.25)

        before = read_settings(unit, state)
        unit.turn(1)
        assert read_settings(unit, state) == before
        for index, (knob, start) in enumerate(zip(CLOUD_CONTROLS, physical)):
            sweep(unit, knob, start, start + 185)
            unit.wait(0.22)
            after = read_settings(unit, state)
            for other, (old, new) in enumerate(zip(before, after)):
                if other != index:
                    assert new == old, (knob, before, after)
                elif candidate:
                    assert 1 <= new - old <= 13, (knob, before, after)
                else:
                    assert abs(new - ((start + 185) >> 5)) <= 5, (knob, before, after)
            before = after
        unit.release("PAD3")


class Grain(NamedTuple):
    start: int
    age: int
    duration: int
    pitch: float
    shape: float
    pan: float


def engine_snapshot(unit, state, dump):
    # Read one render snapshot so an age and its active flag come from the same block.
    dump.unlink(missing_ok=True)
    unit._monitor(f'pmemsave {state + 0x24:#x} 0x110 "{dump}"')
    deadline = time.monotonic() + 2
    while not dump.exists() or dump.stat().st_size != 0x110:
        assert time.monotonic() < deadline, "DM-404 did not return the grain state"
        unit.wait(0.005)
    data = dump.read_bytes()
    countdown, = struct.unpack_from("<I", data, 12)
    voices = {}
    for slot in range(8):
        start, age, duration, active, _, pitch, shape, pan = struct.unpack_from(
            "<4I4f", data, 16 + slot * GRAIN_STRIDE
        )
        if active:
            voices[slot] = Grain(start, age, duration, pitch, shape, pan)
    return countdown, voices


def test_cloud_edits_reach_playing_grains(boot_unit, response_image, pcm_emulator,
                                         split_tone_card, tmp_path):
    dump = tmp_path / "grain-engine.bin"
    with boot_unit(lambda _: None, image=response_image, media=split_tone_card,
                   emulator_type=pcm_emulator) as unit:
        state = open_grains(unit)
        unit.turn(1)
        for knob in CLOUD_CONTROLS:
            sweep(unit, knob, 0, 4095)
            unit.wait(0.22)
        assert cloud_settings(unit, state) == (127, 127, 127)
        sweep(unit, "CTRL2", 4095, 0)
        wait_audio(unit, 0.80)
        assert cloud_settings(unit, state) == (127, 0, 127)

        # Increase density near the start of a 320 ms wait. The new wait
        # must fit the 80 ms interval while the prior grains keep playing.
        deadline = time.monotonic() + 4
        while True:
            countdown, old_voices = engine_snapshot(unit, state, dump)
            if countdown >= 12500 and old_voices:
                break
            assert time.monotonic() < deadline, f"Expected the low-density interval, got {countdown}"
            wait_audio(unit, 0.022)
        unit.set_knob("CTRL2", 4095)
        wait_audio(unit, 0.155)
        countdown, voices = engine_snapshot(unit, state, dump)
        assert cloud_settings(unit, state)[1] == 127
        assert countdown <= 4000, f"Density kept the old countdown of {countdown} samples"
        assert any(slot in voices and voices[slot].age > old.age
                   for slot, old in old_voices.items()), "Density interrupted existing voices"

        # A zero-spread cloud converges on a common source position promptly.
        starts = {grain.start for grain in voices.values()}
        assert len(starts) > 1, starts
        unit.set_knob("CTRL1", 0)
        wait_audio(unit, 0.175)
        _, voices = engine_snapshot(unit, state, dump)
        assert cloud_settings(unit, state)[0] == 0
        starts = {grain.start for grain in voices.values()}
        assert len(starts) == 1, f"Previously spread-out grains remain active at {starts}"

        # Reducing SIZE replaces the old long cloud with 10 ms grains.
        unit.set_knob("CTRL3", 0)
        wait_audio(unit, 0.175)
        _, voices = engine_snapshot(unit, state, dump)
        assert cloud_settings(unit, state)[2] == 0
        durations = {grain.duration for grain in voices.values()}
        assert durations == {480}, f"Expected only 10 ms grains, got lengths {durations}"
        unit.release("PAD3")


@pytest.mark.parametrize("candidate", (False, True), ids=("release", "candidate"))
def test_density_changes_spacing_within_an_original_step(candidate, boot_unit,
                                                        release_image, response_image,
                                                        pcm_emulator, split_tone_card, tmp_path):
    image = response_image if candidate else release_image
    dump = tmp_path / "density-engine.bin"
    with boot_unit(lambda _: None, image=image, media=split_tone_card,
                   emulator_type=pcm_emulator) as unit:
        state = open_grains(unit)
        select_long_size(unit)
        observations = []
        previous = 0
        for target in (1780, 1960, 2160):
            sweep(unit, "CTRL2", previous, target)
            wait_audio(unit, 0.28)
            density = cloud_settings(unit, state)[1]
            display = pixels(unit.frame, (46, 0, 83, 7))
            countdown, voices = engine_snapshot(unit, state, dump)
            youngest = min(voices.values(), key=lambda grain: grain.age)
            interval = countdown + youngest.age
            assert youngest.duration == 30720
            assert 2 + (7 * density >> 7) == 5, f"Expected the same old density step, got {density}"
            expected = 30720 * 127 // (2 * 127 + 6 * density) if candidate else 30720 // 5
            assert abs(interval - expected) <= 1, (density, interval, expected)
            observations.append((density, interval, display))
            previous = target
        assert len({density for density, _, _ in observations}) == 3
        if candidate:
            assert len({interval for _, interval, _ in observations}) == 3
        assert len({display for _, _, display in observations}) == (3 if candidate else 1)
        print("Density value and interval in samples:", [(value, interval) for value, interval, _ in observations])
        unit.release("PAD3")


def test_shape_page_edits_reach_playing_grains(boot_unit, response_image, pcm_emulator,
                                              split_tone_card, tmp_path):
    dump = tmp_path / "shape-engine.bin"
    with boot_unit(lambda _: None, image=response_image, media=split_tone_card,
                   emulator_type=pcm_emulator) as unit:
        state = open_grains(unit)
        select_long_size(unit)
        unit.turn(1)

        # Set the three SHAPE-page settings to their maximum. CTRL 3 is
        # already at its physical stop from setting SIZE on the prior page.
        for knob in CLOUD_CONTROLS[:2]:
            sweep(unit, knob, 0, 4095)
            unit.wait(0.24)
        wait_audio(unit, 0.8)
        assert shape_settings(unit, state) == (127, 127, 127)
        _, voices = engine_snapshot(unit, state, dump)
        old_shape = max(grain.shape for grain in voices.values())
        assert any(abs(grain.pitch - 1) > 0.01 for grain in voices.values())
        assert any(abs(grain.pan) > 0.05 for grain in voices.values())

        unit.set_knob("CTRL1", 0)
        wait_audio(unit, 0.175)
        assert shape_settings(unit, state)[0] == 0
        _, voices = engine_snapshot(unit, state, dump)
        assert voices and all(abs(grain.shape - old_shape) > 0.1 for grain in voices.values())

        unit.set_knob("CTRL2", 0)
        wait_audio(unit, 0.175)
        assert shape_settings(unit, state)[1] == 0
        _, voices = engine_snapshot(unit, state, dump)
        assert voices and all(grain.pitch == pytest.approx(1) for grain in voices.values())

        unit.set_knob("CTRL3", 0)
        wait_audio(unit, 0.175)
        assert shape_settings(unit, state)[2] == 0
        _, voices = engine_snapshot(unit, state, dump)
        assert voices and all(grain.pan == pytest.approx(0) for grain in voices.values())
        assert all(grain.duration == 30720 for grain in voices.values())
        unit.release("PAD3")
