.syntax unified
.thumb
.fpu fpv5-d16

.equ AUDIO_FAST_VOICES, 0
.equ AUDIO_FADING_VOICES, 4
.equ AUDIO_FADE_LEFT, 8
.equ AUDIO_FAST_NEXT, 12
.equ AUDIO_ENGINE, 16
.equ PANEL_EVENT_IS_REPLAY, 0x837e98a0

.global grains_input, grains_page, pos_glide, voice_interval, density_gain, voice_spawn, voice_phase, voice_gain
.global grains_pad_route, density_display
.thumb_func
grains_pad_route:
    @ The looper sets this byte only around its synthetic panel dispatch.
    ldr r1, =PANEL_EVENT_IS_REPLAY
    ldrb r1, [r1]
    cbz r1, 1f
    ldr r1, [sp, #0x14]    @ Engine state saved by the panel event handler.
    cbz r1, 1f
    ldr.w r1, [r1, #0x270]
    cbz r1, 2f             @ Grains replay uses the regular note path.
1:  ldr.w r1, [r8]
    b.w grains_pad_mark_gate
2:  b.w grains_pad_note

.thumb_func
grains_input:
    movw r2, #0x1a6c
    cmp r6, #0           @ Grains only.
    bne 1f
    ldr.w r3, [r4, #0x164]
    cmp r9, #0
    beq 3f               @ POS on the first page.
    cmp r9, #3
    blo 1f
    cmp r9, #8
    bhi 1f
    subs r3, #1          @ SPREAD, DENSITY and SIZE on the second page.
    cmp r9, #6
    it hs
    subhs r3, #1         @ SHAPE, RANDOM and STEREO on the third page.
3:  cbnz r3, 1f
    ldr r3, [sl, r2]       @ Original system settings object null check.
    cbz r3, 2f
    push.w {r0-r3, ip, lr}
    ldr r2, [sp, #24]      @ Original packed-parameter shift.
    ldr r3, [r0]
    lsrs r2, r3, r2
    and r2, r2, #127
    mov r3, r9
    mov r0, r4
    bl relative_control
    str r0, [sp, #4]       @ Replace the original input value in saved r1.
    ldr r2, [sp]
    ldr r2, [r2]
    ldr r3, [sp, #24]
    lsrs r2, r3
    and r2, r2, #127
    cmp r0, r2
    pop.w {r0-r3, ip, lr}
    beq 2f
    b.w grains_input_apply  @ Use the original packed store, redraw and recorder path.
1:  b.w grains_input_original
2:  b.w grains_input_ignore

.thumb_func
grains_page:
    push.w {r0-r3, ip, lr}
    mov r0, r2
    bl track_grains_page
    pop.w {r0-r3, ip, lr}
    ldr.w r0, [r2, #0x270]
    b.w grains_page_resume

.thumb_func
pos_glide:
    push.w {r0-r3, ip, lr}
    mov r0, fp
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
    ldr r1, [sp, #0x38]    @ Page group in the Grains display.
    cmp r1, #1
    bne 1f
    cmp fp, #1             @ Middle column.
    bne 1f
    ldr r1, [sp, #0x74]
    ubfx r1, r1, #14, #7   @ Apply the same effective value as the renderer.
    bl format_density
    b.w density_display_suffix
1:  ldr r1, =0x83837e9e    @ Firmware's "%d" formatter for all other fields.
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
