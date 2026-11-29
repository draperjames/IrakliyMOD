/* 4 KiB of upper SDRAM, outside every COPY and ZERO range in 2.59 beta. */
MEMORY { PAYLOAD (rwx) : ORIGIN = 0x83fd0000, LENGTH = 4K }

grains_input_original = 0x83835aa6;
grains_input_ignore   = 0x83835a2e;
grains_input_apply    = 0x83835c4e;
grains_page_resume    = 0x83835d56;
grains_pad_mark_gate  = 0x8383510e;
grains_pad_note       = 0x83835218;
pos_glide_resume      = 0x83830ea8;
voice_interval_resume = 0x8382f660;
density_gain_resume   = 0x8382f72a;
density_display_original = 0x8383647a;
density_display_suffix   = 0x8383647c;
voice_spawn_resume    = 0x8382faac;
voice_phase_resume    = 0x8382fbcc;
voice_gain_resume     = 0x8382fcb4;

SECTIONS {
    .payload : {
        *(.text*)
        *(.rodata*)
        *(.payload_state)
        . = ALIGN(4);
    } > PAYLOAD

    .unexpected : { *(.bss*) *(.data*) *(COMMON) } > PAYLOAD
    /DISCARD/ : { *(.ARM.attributes) *(.comment) *(.note.GNU-stack) }
}
ASSERT(SIZEOF(.unexpected) == 0, "payload has data outside the copied section")
