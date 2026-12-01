// Runtime additions for the exact 2.66 beta APP1. Offsets are byte offsets
// into the existing firmware's state as used by the hook sites in hooks.S.
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum {
    KNOB_MAX = 127,
    STOP_DEADBAND = 3,
    GRAINS_PAGE = 0x164,
    UI_MODE = 0x270,
    PAD_SLOT = 0x0c,
    PACKED_GRAINS = 0x04,
    PACKED_CLOUD = 0x2ac,
    PACKED_SHAPE = 0x170,
    STATE_EXTENSION = 0x10,
    NOTE_SEQUENCE = 0xf54,
    POS_GLIDE_SAMPLES = 0x1044,
    GRAIN_ENGINE = 0x24,
    CTRL1_ADC = 0x8024694c,
    ADC_STRIDE = 4,
    VOICE_COUNT = 8,
    TRANSITION_STEPS = 3,
    FADE_SAMPLES = 768, // 16 ms at 48 kHz, in whole 64-sample render blocks.
};

typedef enum { POSITION, SPREAD, DENSITY, SIZE, SHAPE, PITCH_RANDOM, STEREO, CONTROL_COUNT } Control;

// 2.66 resolves these parameter numbers to the same packed fields in its UI.
static const struct {
    uint16_t offset;
    uint8_t shift, knob;
} controls[CONTROL_COUNT] = {
    [POSITION] = {PACKED_GRAINS, 0, 0},
    [SPREAD] = {PACKED_CLOUD, 0, 0},
    [DENSITY] = {PACKED_GRAINS, 14, 1},
    [SIZE] = {PACKED_GRAINS, 7, 2},
    [SHAPE] = {PACKED_SHAPE, 0, 0},
    [PITCH_RANDOM] = {PACKED_SHAPE, 7, 1},
    [STEREO] = {PACKED_SHAPE, 14, 2},
};

static const Control page_controls[] = {POSITION, SPREAD, SHAPE, CONTROL_COUNT};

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
    uint32_t sample, pad, note, last[CONTROL_COUNT], interval;
    bool gate, retrigger, reserving_voice, retime_density;
} AudioState;

_Static_assert(sizeof(Voice) == 0x20 && offsetof(Engine, voice) == 0x10,
               "voice layout must match the 2.66 renderer");
_Static_assert(offsetof(AudioState, fast_voices) == 0 &&
               offsetof(AudioState, fading_voices) == 4 &&
               offsetof(AudioState, fade_left) == 8 &&
               offsetof(AudioState, fast_next) == 12 &&
               offsetof(AudioState, engine) == 16,
               "audio overlay layout must match hooks.S");

typedef struct {
    const uint32_t *state;
    uint32_t pad, sample, note, physical, logical, applied;
} KnobAnchor;

typedef struct {
    const uint32_t *state;
    uint32_t pad, sample, note, value;
} ManualEdit;

#define PAYLOAD_STATE __attribute__((section(".payload_state")))
AudioState audio PAYLOAD_STATE = {0};
static KnobAnchor anchors[CONTROL_COUNT] PAYLOAD_STATE = {0};
static uint32_t tracked_page PAYLOAD_STATE = UINT32_MAX;
static volatile ManualEdit manual_edits[CONTROL_COUNT] PAYLOAD_STATE = {0};

static uint32_t word(const uint32_t *state, unsigned offset)
{
    return state[offset / sizeof(*state)];
}

static uint32_t note_sequence(const uint32_t *state)
{
    uint32_t extension = word(state, STATE_EXTENSION);
    return extension >= 0x200 ? word(state, extension + NOTE_SEQUENCE) : 0;
}

static uint32_t stored_value(const uint32_t *state, Control control)
{
    return (word(state, controls[control].offset) >> controls[control].shift) & KNOB_MAX;
}

static bool anchor_matches(const KnobAnchor *anchor, const uint32_t *state,
                           uint32_t note, uint32_t value)
{
    return anchor->state == state && anchor->applied == value &&
           anchor->pad == word(state, PAD_SLOT) && anchor->sample == word(state, GRAIN_ENGINE) &&
           anchor->note == note;
}

static void set_anchor(KnobAnchor *anchor, const uint32_t *state, uint32_t note,
                       uint32_t physical, uint32_t logical)
{
    anchor->state = state;
    anchor->pad = word(state, PAD_SLOT);
    anchor->sample = word(state, GRAIN_ENGINE);
    anchor->note = note;
    anchor->physical = physical;
    anchor->logical = logical;
    anchor->applied = logical;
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

void track_grains_page(const uint32_t *state)
{
    uint32_t page = word(state, UI_MODE) ? UINT32_MAX : word(state, GRAINS_PAGE);
    if (tracked_page != page) {
        tracked_page = page;
        for (unsigned i = 0; i < CONTROL_COUNT; ++i) {
            anchors[i].state = 0;
        }
    }
    if (page >= sizeof(page_controls) / sizeof(*page_controls) - 1) {
        return;
    }
    uint32_t note = page ? 0 : note_sequence(state);
    for (Control control = page_controls[page]; control < page_controls[page + 1]; ++control) {
        KnobAnchor *anchor = &anchors[control];
        uint32_t value = stored_value(state, control);
        if (!anchor_matches(anchor, state, note, value)) {
            uintptr_t adc = CTRL1_ADC + controls[control].knob * ADC_STRIDE;
            uint32_t physical = *(volatile const uint8_t *)adc & KNOB_MAX;
            set_anchor(anchor, state, note, knob_position(physical), value);
        }
    }
}

static uint32_t scale_movement(uint32_t delta, uint32_t travel, uint32_t room)
{
    if (room <= travel) {
        // Round toward the direction of travel so the first reported move
        // can change the value even when its available range is compressed.
        return (delta * room + travel - 1) / travel;
    }
    // Keep the gain close to one around the anchor, then increase it
    // smoothly so the far mechanical stop still reaches the endpoint.
    uint32_t square = travel * travel;
    return delta + ((room - travel) * delta * delta + square / 2) / square;
}

static uint32_t relative_control(const uint32_t *state, uint32_t physical, uint32_t value,
                          unsigned parameter)
{
    Control control = parameter ? parameter - 2 : POSITION;
    KnobAnchor *anchor = &anchors[control];
    uint32_t note = control == POSITION ? note_sequence(state) : 0;
    physical = knob_position(physical);
    if (!anchor_matches(anchor, state, note, value)) {
        // A source change can be handled before its next OLED redraw.
        set_anchor(anchor, state, note, physical, value);
        return value;
    }
    if (physical == anchor->physical) {
        value = anchor->logical;
    } else if (physical > anchor->physical) {
        value = anchor->logical + scale_movement(physical - anchor->physical,
            KNOB_MAX - anchor->physical, KNOB_MAX - anchor->logical);
    } else {
        value = anchor->logical - scale_movement(anchor->physical - physical,
            anchor->physical, anchor->logical);
    }

    if (value != anchor->applied) {
        volatile ManualEdit *edit = &manual_edits[control];
        edit->state = 0;
        edit->pad = anchor->pad;
        edit->sample = anchor->sample;
        edit->note = anchor->note;
        edit->value = value;
        edit->state = state;
        anchor->applied = value;
    }
    if ((physical == 0 && value == 0) || (physical == KNOB_MAX && value == KNOB_MAX)) {
        set_anchor(anchor, state, note, physical, value);
    }
    return value;
}

uint32_t grains_knob_value(const uint32_t *state, uint32_t physical, uint32_t value,
                           unsigned parameter)
{
    if (!state || word(state, UI_MODE)) {
        return physical;
    }
    uint32_t page = word(state, GRAINS_PAGE);
    if ((page == 0 && parameter == 0) ||
        (page == 1 && parameter >= 3 && parameter <= 5) ||
        (page == 2 && parameter >= 6 && parameter <= 8)) {
        return relative_control(state, physical, value, parameter);
    }
    return physical;
}

static bool is_manual_edit(Control control, const uint32_t *state, uint32_t sample,
                           uint32_t pad, uint32_t note, uint32_t value)
{
    const volatile ManualEdit *edit = &manual_edits[control];
    return edit->state == state && edit->pad == pad && edit->sample == sample &&
           (control != POSITION || edit->note == note) && edit->value == value;
}

void end_glide_on_manual_pos(uint32_t *state, uint32_t extension)
{
    uint32_t *remaining = &state[(extension + POS_GLIDE_SAMPLES) / sizeof(*state)];
    if (*remaining && !word(state, UI_MODE) &&
        is_manual_edit(POSITION, state, word(state, GRAIN_ENGINE), word(state, PAD_SLOT),
                       note_sequence(state), stored_value(state, POSITION))) {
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

static bool start_transition(Engine *engine)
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
        return false;
    }

    audio.fading_voices = active;
    audio.fade_left = active ? FADE_SAMPLES : 0;
    audio.fast_next = true;
    audio.retrigger = false;
    engine->spawn_in = 0;
    return true;
}

uint32_t grain_interval(Engine *engine, uint32_t stock_interval, uint32_t duration, uint32_t density)
{
    if (audio.engine != engine) {
        return stock_interval;
    }
    // Interpolate the grain rate with the firmware's full 7-bit value.
    // Keep the original range of two to eight starts per grain duration.
    uint32_t rate = 2 * KNOB_MAX + 6 * density;
    uint32_t interval = duration * KNOB_MAX / rate;
    if (!interval) {
        interval = 1;
    }
    if (audio.retime_density && audio.interval) {
        // Keep the same fraction of the wait, using the actual old and new
        // intervals from the renderer. This also retains any timing jitter.
        engine->spawn_in = (engine->spawn_in * interval + audio.interval / 2) / audio.interval;
    }
    audio.interval = interval;
    audio.retime_density = false;
    return interval;
}

void format_density(char *text, uint32_t density)
{
    uint32_t tenths = 20 + (60 * density + KNOB_MAX / 2) / KNOB_MAX;
    text[0] = '0' + tenths / 10;
    text[1] = '.';
    text[2] = '0' + tenths % 10;
    text[3] = '\0';
}

typedef void (*Render)(Engine *, void *, uint32_t, uint32_t *);
#define ORIGINAL_RENDER ((Render)0x838304e9)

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
        audio.interval = 0;
    }
    if (!gate) {
        audio.retrigger = false;
        audio.fast_next = false;
    } else if (!audio.gate || audio.note != note) {
        audio.retrigger = true;
    }
    audio.gate = gate;
    audio.note = note;

    bool moved = false;
    audio.retime_density = false;
    uint32_t values[CONTROL_COUNT];
    for (Control control = POSITION; control < CONTROL_COUNT; ++control) {
        uint32_t value = stored_value(state, control);
        values[control] = value;
        uint32_t before = audio.last[control];
        bool edited = is_manual_edit(control, state, engine->sample, pad, note, value);
        if (control == DENSITY) {
            audio.retime_density = gate && edited && value != before && !audio.reserving_voice;
        } else {
            uint32_t distance = value > before ? value - before : before - value;
            bool endpoint = value == 0 || value == KNOB_MAX;
            moved |= edited && distance && (distance >= TRANSITION_STEPS || endpoint);
        }
        if (!gate || !edited || control == DENSITY) {
            audio.last[control] = value;
        }
    }
    if (gate && !audio.fading_voices && (audio.retrigger || moved) && start_transition(engine)) {
        for (Control control = POSITION; control < CONTROL_COUNT; ++control) {
            audio.last[control] = values[control];
        }
    }
    if (audio.reserving_voice && engine->spawn_in < count) {
        engine->spawn_in = count;
    }

    ORIGINAL_RENDER(engine, mix, count, params);

    if (audio.fading_voices) {
        advance_fade(engine, count);
    }
}
