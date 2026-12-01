/* 4 KiB of upper SDRAM, outside every COPY and ZERO range in 2.66 beta. */
MEMORY { PAYLOAD (rwx) : ORIGIN = 0x83fd0000, LENGTH = 4K }

grains_input_resume    = 0x83836b02;
grains_pad_resume       = 0x83836192;
grains_pad_note         = 0x838365e4;
grains_page_resume     = 0x83836d3c;
pos_glide_resume       = 0x83831b9e;
voice_interval_resume  = 0x83830658;
density_gain_resume    = 0x83830722;
density_display_original = 0x83837456;
density_display_suffix   = 0x83837458;
voice_spawn_resume     = 0x83830aa4;
voice_phase_resume     = 0x83830bc4;
voice_gain_resume      = 0x83830cac;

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
