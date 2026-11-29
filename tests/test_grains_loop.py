"""Verify that only live pad presses select a source while MARK is held."""

from hashlib import sha256
import time

import pytest

from test_custom_controls import holding, import_samples
from test_grains_response import GRAINS_STATE
from tools.make_grains_response import make_grains_response, RELEASE_SHA256


def source_pad(unit):
    state = unit.read_u32(GRAINS_STATE)
    if state and unit.read_u32(state + 0x14):
        return unit.read_u32(state + 0x0C) + 1


def record_pad_loop(unit):
    unit.press("REC", settle=0.20)
    unit.press("PAD1", hold=0.19, settle=0.20)
    unit.press("PAD3", hold=0.22, settle=0.20)
    unit.press("REC", settle=0.30)


def note_counter_address(unit):
    state = unit.read_u32(GRAINS_STATE)
    extension = unit.read_u32(state + 0x10)
    assert extension >= 0x200
    return state + extension + 0xF54


def expect_replay(unit, expected_source, notes):
    counter = note_counter_address(unit)
    before = unit.read_u32(counter)
    deadline = time.monotonic() + 4
    while True:
        assert source_pad(unit) == expected_source, "A replayed pad changed the source"
        if unit.read_u32(counter) >= before + notes:
            return
        assert time.monotonic() < deadline, f"The loop did not replay {notes} pad hits"
        unit.wait(0.03)


@pytest.mark.parametrize("candidate", (False, True), ids=("release", "candidate"))
def test_mark_source_selection_during_loop(candidate, firmware, boot_unit):
    if sha256(firmware).hexdigest() != RELEASE_SHA256:
        pytest.skip("The Grains source-picker comparison uses the exact 2.59 beta release.")
    image = make_grains_response(firmware) if candidate else firmware
    with boot_unit(image=image) as unit:
        import_samples(unit)
        import_samples(unit, file_number=2, pad="PAD2")
        import_samples(unit, pad="PAD4")
        unit.press("PAD2")
        unit.press_with_shift("MARK")
        assert source_pad(unit) == 2

        record_pad_loop(unit)
        expect_replay(unit, expected_source=2, notes=2)
        with holding(unit, "MARK"):
            if candidate:
                # Both recorded pads must keep playing notes over two cycles,
                # even though Pad 1 has a sample and Pad 3 is empty.
                expect_replay(unit, expected_source=2, notes=4)
                unit.press("PAD4", settle=0.5)
                assert source_pad(unit) == 4, "The intentional MARK + PAD4 did not select its sample"
                expect_replay(unit, expected_source=4, notes=2)
            else:
                deadline = time.monotonic() + 4
                selection = source_pad(unit)
                while selection == 2:
                    assert time.monotonic() < deadline, "Timed out reproducing the release's source-selection bug"
                    unit.wait(0.03)
                    selection = source_pad(unit)
                assert selection in (1, None), f"Unexpected automatic source selection {selection}"
