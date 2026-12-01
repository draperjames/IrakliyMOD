.syntax unified
.thumb
.fpu fpv5-d16

.equ AUDIO_FAST_VOICES, 0
.equ AUDIO_FADING_VOICES, 4
.equ AUDIO_FADE_LEFT, 8
.equ AUDIO_FAST_NEXT, 12
.equ AUDIO_ENGINE, 16
.equ GRAINS_STATE, 0x83ffc084
.equ PANEL_EVENT_IS_REPLAY, 0x837e98a0

.global grains_input, grains_page, pos_glide, voice_interval, density_gain, voice_spawn, voice_phase, voice_gain
.global grains_pad_route, density_display
.thumb_func
grains_pad_route:
    ldr r0, =PANEL_EVENT_IS_REPLAY
    ldrb r0, [r0]
    cbz r0, 1f
    cmp r8, #0
    beq 1f
    ldr.w r0, [r8, #0x270]
    cbnz r0, 1f
    orrs r0, r1, r3       @ The original handler's two valid-engine paths.
    beq 1f
    ldr r6, [sp, #0x10]   @ Replayed Grains pads go straight to note dispatch.
    b.w grains_pad_note
1:  ldr.w r0, [r2, #0x98] @ Source-selection latch for live events.
    b.w grains_pad_resume

.thumb_func
grains_input:
    push.w {r0-r3, ip, lr}
    ldr r3, =GRAINS_STATE
    ldr r0, [r3]
    ldr r1, [sp, #8]       @ Physical parameter value.
    ldr r2, [sp]           @ Address of the packed firmware field.
    ldr r3, [sp, #28]      @ Original shift at [sp, #4].
    ldr r2, [r2]
    lsrs r2, r3
    and r2, r2, #127
    mov r3, r6            @ Resolved firmware parameter number.
    bl grains_knob_value
    str r0, [sp, #8]
    pop.w {r0-r3, ip, lr}
    ldr r1, [sp, #4]
    lsls r2, r1
    b.w grains_input_resume

.thumb_func
grains_page:
    push.w {r0-r3, ip, lr}
    mov r0, r6
    bl track_grains_page
    pop.w {r0-r3, ip, lr}
    ldr.w r0, [r6, #0x270]
    b.w grains_page_resume

.thumb_func
pos_glide:
    push.w {r0-r3, ip, lr}
    mov r0, sl
    mov r1, ip
    bl end_glide_on_manual_pos
    pop.w {r0-r3, ip, lr}
    and r6, r1, #127
    b.w pos_glide_resume

.thumb_func
voice_interval:
    push.w {r0-r3, ip, lr}
    ldr r0, [sp, #0x64 + 24]
    mov r1, r3
    ldr r2, [sp, #0x40 + 24]  @ The original sample-limited grain duration.
    ldr r3, [sp, #0x5c + 24]
    ldr r3, [r3, #8]           @ Effective density, including modulation.
    bl grain_interval
    str r0, [sp, #0x38 + 24]
    pop.w {r0-r3, ip, lr}
    ldr r3, [sp, #0x5c]
    b.w voice_interval_resume

.thumb_func
density_gain:
    vcvt.f32.u32 s2, s2
    ldr r1, =audio
    ldr r1, [r1, #AUDIO_ENGINE]
    cmp r1, r6
    bne 1f
    ldr r1, [sp, #0x5c]
    ldr r1, [r1, #8]
    vmov s2, r1
    vcvt.f32.u32 s2, s2
    vldr s31, density_per_step
    vmul.f32 s2, s2, s31
    vmov.f32 s31, #2.0
    vadd.f32 s2, s2, s31
1:  b.w density_gain_resume

.thumb_func
density_display:
    ldr r1, [sp, #0x30]    @ Page group in the Grains display.
    cmp r1, #1
    bne 1f
    cmp sl, #1             @ Middle column.
    bne 1f
    ldr r1, [sp, #0x3c]
    ldr.w r1, [r1, #0x270] @ Wander uses a different page layout.
    cbnz r1, 1f
    ldr r1, [sp, #0x7c]
    ubfx r1, r1, #14, #7   @ Apply the same effective value as the renderer.
    bl format_density
    b.w density_display_suffix
1:  ldr r1, =0x83838b73    @ Firmware's "%d" formatter for all other fields.
    b.w density_display_original

.thumb_func
voice_spawn:
    vdiv.f32 s0, s4, s12
    ldr r0, =audio
    ldr r3, [r0, #AUDIO_FAST_NEXT]
    ldr r2, [r0, #AUDIO_FADING_VOICES]
    ldr r1, [r0, #AUDIO_FAST_VOICES]
    orrs r3, r3, r2
    orrs r3, r3, r1
    beq 2f
    sub.w r3, sb, r6
    subs r3, #16
    lsrs r3, r3, #5        @ sb points to the just-initialized 32-byte voice.
    movs r2, #1
    lsls r2, r2, r3
    ldr r3, [r0, #AUDIO_FADING_VOICES]
    bics r3, r2           @ A reused voice never inherits its old fade.
    str r3, [r0, #AUDIO_FADING_VOICES]
    bics r1, r2
    ldr r3, [r0, #AUDIO_FAST_NEXT]
    cbz r3, 1f
    orrs r1, r2
    movs r3, #0
    str r3, [r0, #AUDIO_FAST_NEXT]
1:  str r1, [r0, #AUDIO_FAST_VOICES]
2:  b.w voice_spawn_resume

.thumb_func
voice_phase:
    vdiv.f32 s0, s0, s2    @ Original normalized grain age.
    ldr r1, =audio
    ldr r1, [r1, #AUDIO_FAST_VOICES]
    lsr.w r2, sb, #5
    lsrs r1, r1, r2
    lsls r1, r1, #31
    beq 1f
    vcmp.f32 s17, #0
    vmrs APSR_nzcv, FPSCR
    vmov.f32 s4, s20
    it gt
    vmulgt.f32 s4, s27, s20   @ End of the original attack, including FLAT.
    vcmp.f32 s0, s4
    vmrs APSR_nzcv, FPSCR
    bge 1f
    sub.w r1, r8, #1
    vmov s6, r1
    vcvt.f32.u32 s6, s6
    vldr s2, inverse_fade_samples
    vmul.f32 s6, s6, s2
    vcmp.f32 s6, s18
    vmrs APSR_nzcv, FPSCR
    it gt
    vmovgt.f32 s6, s18
    vmul.f32 s6, s6, s4
    vcmp.f32 s6, s0
    vmrs APSR_nzcv, FPSCR
    it gt
    vmovgt.f32 s0, s6          @ Preserve attacks already faster than our ramp.
1:  vcmp.f32 s17, #0        @ Restore the original renderer's pending branch flags.
    vmrs APSR_nzcv, FPSCR
    b.w voice_phase_resume

.thumb_func
voice_gain:
    ldr r1, =audio
    ldr r2, [r1, #AUDIO_FADING_VOICES]
    lsr.w r3, sb, #5
    lsrs r2, r2, r3
    lsls r2, r2, #31
    beq 1f
    ldr r2, [r1, #AUDIO_FADE_LEFT]
    ldr r3, [sp, #0x54]   @ Sample index in the original 64-frame block.
    subs r2, r2, r3
    it lo
    movlo r2, #0
    vmov s2, r2
    vcvt.f32.u32 s2, s2
    vldr s0, inverse_fade_samples
    vmul.f32 s2, s2, s0
    vmul.f32 s16, s16, s2
1:  vldr s0, [fp, #0x10]
    b.w voice_gain_resume

.align 2
inverse_fade_samples:
    .float 0.0013020833333333333  @ 1/768
density_per_step:
    .float 0.047244094488188976   @ 6/127, as used by the interval calculation
.ltorg

.section .note.GNU-stack,"",%progbits
