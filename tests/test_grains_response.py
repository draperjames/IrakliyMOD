"""Exercise the 2.59 beta candidate through real pad, ADC, and PCM paths."""

from array import array
from cmath import exp
from hashlib import sha256
from math import pi, sin, sqrt
from statistics import median
import struct
import subprocess
import sys
import time
import wave

import pytest

from test_custom_controls import import_samples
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
        pytest.skip("The Grains A/B requires the exact IrakliyMOD 2.59 beta release.")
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
    assert unit.read_u32(state + extension + 0x1044), "Expected a legato position glide"
    before = pos(unit, state)
    assert 101 <= before <= 105

    event = unit.audio_frames
    unit.set_knob("CTRL1", 1350)
    wait_audio(unit, 0.25)
    unit.packets = None
    assert 1 <= pos(unit, state) - before <= 8
    destination = median(ratio for ms, ratio, _ in spectrum_windows(packets, event)
                         if 75 <= ms <= 145)
    assert destination > 0.85, "The manually selected region was still waiting on note glide"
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
        sweep(unit, "CTRL1", 2048, 0)  # SPREAD at minimum for the split-tone measurement.
        unit.wait(0.25)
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
