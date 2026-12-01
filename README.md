# IrakliyMOD for SP-404MKII

Unofficial firmware for the Roland SP-404MKII: a sampler with its instruments already inside.

- **KEYS**: a pad's sample as a 10-voice chromatic instrument with a filter, LFOs and a modulation matrix
- **Grains** and **Wander**: granular clouds and three wandering playheads
- **Synth** and **FM6**: a four-voice synth and a six-operator DX7 emulation that loads DX7 banks from the SD card
- **FM drums**: 13 FM kits with a step sequencer (Euclid, probability, automation)
- **SOMA**: a pair of cross-fed delays you can play, inspired by the SOMA Laboratory Lyra-8 (new in 2.60)
- **Bounce in place**, **MIDI Capture**, **FX MOD**, **Shimmer** and **Cloud** reverbs

**Manual and download:** https://imd1982-hub.github.io/IrakliyMOD/

**Builds:** 2.65 beta and 2.66 beta (emulation only). The repository does not carry Roland’s firmware: on the [site](https://imd1982-hub.github.io/IrakliyMOD/#install) you choose your own `SP404MKII_APP1.bin` from the official Roland 5.52 update and the page adds IrakliyMOD to it in your browser (patches: [patches/](patches/)). Manual: [IrakliyMOD_manual.pdf](IrakliyMOD_manual.pdf).

## Grains response candidate

Choose **2.66 beta + Grains response candidate** in the browser builder. Grains
knobs take effect relative to the current value, new grains start sooner and
crossfade edited settings, DENSITY sweeps continuously from 2.0 to 8.0, and loop
replay keeps playing while MARK is held. See [the test and rebuild
instructions](tests/README.md). This candidate has been exercised in DM-404.

## Install

1. The device must run the official Roland firmware **5.52**.
2. Copy `SP404MKII_APP1.bin` from the zip to the root of the SD card.
3. `SHIFT` + `UTILITY` → SETTINGS → VERSION → UPDATE.
4. To go back, install the official 5.52 from Roland the same way.

Experimental firmware made by one person. It is not a Roland product and Roland does not support it. Install it at your own risk, and back up your projects first.

Built on DOOM OS 0.6.1 (MIT), Tracelistener SG / Kits (MIT) and msfa (Apache 2.0). Roland and SP-404 are trademarks of Roland Corporation; Yamaha and DX7 are trademarks of Yamaha Corporation; Lyra-8 is a product of SOMA Laboratory. This project is not affiliated with any of them.
