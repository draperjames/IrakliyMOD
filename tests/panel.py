"""Panel actions shared by the Grains integration tests."""

from contextlib import contextmanager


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
