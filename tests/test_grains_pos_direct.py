"""Check Grains POS pickup before and after the 2.59 beta patch."""

from hashlib import sha256

import pytest

from test_custom_controls import import_samples
from tools.make_grains_pos_direct import RELEASE_SHA256, make_direct_grains_pos


@pytest.mark.parametrize("direct", (False, True), ids=("release", "direct"))
def test_grains_pos_takeover(direct, firmware, boot_unit):
    if sha256(firmware).hexdigest() != RELEASE_SHA256:
        pytest.skip("This comparison is specific to the IrakliyMOD 2.59 beta base image.")

    image = make_direct_grains_pos(firmware) if direct else firmware
    with boot_unit(image=image) as unit:
        import_samples(unit)
        unit.press_with_shift("MARK")
        unit.hold("PAD3")
        unit.wait(0.4)
        state = unit.read_u32(0x83FFC084)  # 2.59 beta Grains engine state pointer
        assert state, "Grains did not load the synthetic sample"

        unit.turn(1)  # Place CTRL 1 far above POS while it controls SPREAD.
        for value in range(2048, 3200, 110):
            unit.set_knob("CTRL1", value)
            unit.wait(0.022)
        unit.wait(0.35)  # Let pending ADC events finish on the SPREAD page.
        unit.turn(-1)

        def position():
            return unit.read_u32(state + 4) & 0x7F

        before = position()
        assert 14 <= before <= 18, "Opening the POS page changed the pad's initial position"

        for value in range(3200, 3700, 70):
            unit.set_knob("CTRL1", value)
            unit.wait(0.03)
        unit.wait(0.22)

        if direct:
            assert position() >= 106, "The knob did not take over above the stored position"
        else:
            assert position() == before, "The release unexpectedly accepted a move above the stored position"
        unit.release("PAD3")
