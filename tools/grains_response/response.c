// Runtime additions for the exact 2.59 beta APP1. Offsets are byte offsets
// into the existing firmware's state as used by the hook sites in hooks.S.
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum {
    KNOB_MAX = 127,
    STOP_DEADBAND = 3,
    POS_PAGE = 0x164,
    UI_MODE = 0x270,
    PAD_SLOT = 0x0c,
    PACKED_POS = 0x04,
    STATE_EXTENSION = 0x10,
    NOTE_SEQUENCE = 0xf54,
    POS_GLIDE_SAMPLES = 0x1044,
    GRAIN_ENGINE = 0x24,
    CTRL1_ADC = 0x8024694c,
    VOICE_COUNT = 8,
    TRANSITION_STEPS = 3,
    FADE_SAMPLES = 768, // 16 ms at 48 kHz, in whole 64-sample render blocks.
};

typedef struct {
    uint32_t source_start, age, duration, active;
    float cursor, pitch, shape, pan;
} Voice;

typedef struct {
    uint32_t sample, frames, channels, spawn_in;
    Voice voice[VOICE_COUNT];
} Engine;

// The first four members are read by the in-loop Thumb hooks.
typedef struct {
    uint32_t fast_voices, fading_voices, fade_left, fast_next;
    Engine *engine;
    uint32_t sample, pad, note, last_position;
    bool gate, retrigger, reserving_voice;
} AudioState;

_Static_assert(sizeof(Voice) == 0x20 && offsetof(Engine, voice) == 0x10,
               "voice layout must match the 2.59 renderer");
_Static_assert(offsetof(AudioState, fast_voices) == 0 &&
               offsetof(AudioState, fading_voices) == 4 &&
               offsetof(AudioState, fade_left) == 8 &&
               offsetof(AudioState, fast_next) == 12,
               "audio overlay layout must match hooks.S");

typedef struct {
    const uint32_t *state;
    uint32_t pad, sample, note, physical, logical, applied;
    bool on_pos_page;
} KnobAnchor;

typedef struct {
    const uint32_t *state;
    uint32_t pad, sample, note, position;
} ManualEdit;

#define PAYLOAD_STATE __attribute__((section(".payload_state")))
AudioState audio PAYLOAD_STATE = {0};
static KnobAnchor anchor PAYLOAD_STATE = {0};
static volatile ManualEdit manual_edit PAYLOAD_STATE = {0};

static uint32_t word(const uint32_t *state, unsigned offset)
{
    return state[offset / sizeof(*state)];
}

static uint32_t note_sequence(const uint32_t *state)
{
    uint32_t extension = word(state, STATE_EXTENSION);
    return extension >= 0x200 ? word(state, extension + NOTE_SEQUENCE) : 0;
}

static bool anchor_matches(const uint32_t *state, uint32_t position)
{
    return anchor.on_pos_page && anchor.state == state && anchor.applied == position &&
           anchor.pad == word(state, PAD_SLOT) && anchor.sample == word(state, GRAIN_ENGINE) &&
           anchor.note == note_sequence(state);
}

static void set_anchor(const uint32_t *state, uint32_t physical, uint32_t logical)
{
    anchor.state = state;
    anchor.pad = word(state, PAD_SLOT);
    anchor.sample = word(state, GRAIN_ENGINE);
    anchor.note = note_sequence(state);
    anchor.physical = physical;
    anchor.logical = logical;
    anchor.applied = logical;
    anchor.on_pos_page = true;
}

static uint32_t knob_position(uint32_t raw)
{
    // The firmware can suppress the last few ADC steps of a slow turn.
    // Treat either end of that tolerance as the physical stop.
    if (raw <= STOP_DEADBAND) {
        return 0;
    }
    return raw >= KNOB_MAX - STOP_DEADBAND ? KNOB_MAX : raw;
}

void track_pos_page(const uint32_t *state)
{
    if (word(state, UI_MODE) || word(state, POS_PAGE) % 3) {
        anchor.on_pos_page = false;
        return;
    }
    uint32_t position = word(state, PACKED_POS) & KNOB_MAX;
    if (!anchor_matches(state, position)) {
        uint32_t physical = *(volatile const uint8_t *)CTRL1_ADC;
        set_anchor(state, knob_position(physical & KNOB_MAX), position);
    }
}

static uint32_t scale_movement(uint32_t delta, uint32_t travel, uint32_t room)
{
    if (room <= travel) {
        // Round toward the direction of travel so the first reported move
        // can change POS even when its available range is compressed.
        return (delta * room + travel - 1) / travel;
    }
    // Keep the gain close to one around the anchor, then increase it
    // smoothly so the far mechanical stop still reaches the endpoint.
    uint32_t square = travel * travel;
    return delta + ((room - travel) * delta * delta + square / 2) / square;
}

uint32_t relative_pos(const uint32_t *state, uint32_t physical, uint32_t position)
{
    physical = knob_position(physical);
    if (!anchor_matches(state, position)) {
        // A source change can be handled before its next OLED redraw.
        set_anchor(state, physical, position);
        return position;
    }
    if (physical == anchor.physical) {
        position = anchor.logical;
    } else if (physical > anchor.physical) {
        position = anchor.logical + scale_movement(physical - anchor.physical,
            KNOB_MAX - anchor.physical, KNOB_MAX - anchor.logical);
    } else {
        position = anchor.logical - scale_movement(anchor.physical - physical,
            anchor.physical, anchor.logical);
    }

    if (position != anchor.applied) {
        manual_edit.state = 0;
        manual_edit.pad = anchor.pad;
        manual_edit.sample = anchor.sample;
        manual_edit.note = anchor.note;
        manual_edit.position = position;
        manual_edit.state = state;
        anchor.applied = position;
    }
    if ((physical == 0 && position == 0) ||
        (physical == KNOB_MAX && position == KNOB_MAX)) {
        set_anchor(state, physical, position);
    }
    return position;
}

static bool is_manual_position(const uint32_t *state, uint32_t sample, uint32_t pad,
                               uint32_t note, uint32_t position)
{
    return manual_edit.state == state && manual_edit.pad == pad &&
           manual_edit.sample == sample && manual_edit.note == note &&
           manual_edit.position == position;
}

void end_glide_on_manual_pos(uint32_t *state, uint32_t extension)
{
    uint32_t *remaining = &state[(extension + POS_GLIDE_SAMPLES) / sizeof(*state)];
    if (*remaining && !word(state, UI_MODE) &&
        is_manual_position(state, word(state, GRAIN_ENGINE), word(state, PAD_SLOT),
                           note_sequence(state), word(state, PACKED_POS) & KNOB_MAX)) {
        // A deliberate knob edit takes over from a still-gliding note.
        // Let the crossfade handle the resulting change in grain position.
        *remaining = 0;
        audio.retrigger = true;
    }
}

static void advance_fade(Engine *engine, uint32_t count)
{
    if (audio.fade_left > count) {
        audio.fade_left -= count;
        return;
    }
    for (unsigned i = 0; i < VOICE_COUNT; ++i) {
        if (audio.fading_voices & (1u << i)) {
            engine->voice[i].active = 0;
        }
    }
    audio.fast_voices &= ~audio.fading_voices;
    audio.fading_voices = 0;
    audio.fade_left = 0;
    audio.reserving_voice = false;
}

static void start_transition(Engine *engine, uint32_t position)
{
    uint32_t active = 0;
    unsigned oldest = 0;
    for (unsigned i = 0; i < VOICE_COUNT; ++i) {
        const Voice *voice = &engine->voice[i];
        if (voice->active) {
            active |= 1u << i;
            const Voice *previous = &engine->voice[oldest];
            if (voice->age * previous->duration > previous->age * voice->duration) {
                oldest = i;
            }
        }
    }

    if (active == (1u << VOICE_COUNT) - 1) {
        // Keep the full pool bounded. Fade one nearly spent slot first
        // and leave the other voices playing until a replacement can start.
        audio.fading_voices = 1u << oldest;
        audio.fade_left = FADE_SAMPLES;
        audio.reserving_voice = true;
        return;
    }

    audio.fading_voices = active;
    audio.fade_left = active ? FADE_SAMPLES : 0;
    audio.fast_next = true;
    audio.last_position = position;
    audio.retrigger = false;
    engine->spawn_in = 0;
}

typedef void (*Render)(Engine *, void *, uint32_t, uint32_t *);
#define ORIGINAL_RENDER ((Render)0x8382f4f1)

void render_grains(Engine *engine, void *mix, uint32_t count, uint32_t *params)
{
    const uint32_t *state = (const uint32_t *)((const uint8_t *)engine - GRAIN_ENGINE);
    if (word(state, UI_MODE)) {
        audio.fast_voices = 0;
        audio.fading_voices = 0;
        audio.fast_next = 0;
        audio.engine = 0;
        ORIGINAL_RENDER(engine, mix, count, params);
        return;
    }
    uint32_t pad = word(state, PAD_SLOT);
    uint32_t note = note_sequence(state);
    uint32_t stored_pos = word(state, PACKED_POS) & KNOB_MAX;
    bool gate = params[3] && engine->sample;
    if (audio.engine != engine || audio.sample != engine->sample || audio.pad != pad) {
        audio.fast_voices = 0;
        audio.fading_voices = 0;
        audio.fade_left = 0;
        audio.fast_next = 0;
        audio.engine = engine;
        audio.sample = engine->sample;
        audio.pad = pad;
        audio.gate = false;
        audio.retrigger = false;
        audio.reserving_voice = false;
    }
    bool edited = is_manual_position(state, engine->sample, pad, note, stored_pos);
    if (!gate) {
        audio.retrigger = false;
        audio.fast_next = false;
    } else if (!audio.gate || audio.note != note) {
        audio.retrigger = true;
    }
    audio.gate = gate;
    audio.note = note;

    uint32_t last = audio.last_position;
    uint32_t distance = stored_pos > last ? stored_pos - last : last - stored_pos;
    bool endpoint = stored_pos == 0 || stored_pos == KNOB_MAX;
    bool moved = edited && distance && (distance >= TRANSITION_STEPS || endpoint);
    if (gate && !audio.fading_voices && (audio.retrigger || moved)) {
        start_transition(engine, stored_pos);
    }
    if (!edited && !audio.retrigger) {
        audio.last_position = stored_pos;
    }
    if (audio.reserving_voice && engine->spawn_in < count) {
        engine->spawn_in = count;
    }

    ORIGINAL_RENDER(engine, mix, count, params);

    if (audio.fading_voices) {
        advance_fade(engine, count);
    }
}
