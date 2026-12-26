#ifndef R52_SOUND_MENU_AUDIO_H
#define R52_SOUND_MENU_AUDIO_H
#include <stdint.h>

/* GUI readers only. Zero denotes the factory sample. Names remain immutable
 * until the next cold boot. File indexes start at 1, with a maximum of 8. */
uint32_t sound_count(void);
const char *sound_name(uint32_t index);
uint32_t sound_current(void);
uint32_t sound_display(void);  /* Includes a pending user choice. */
uint32_t sound_busy(void);
uint32_t sound_error(void);
int sound_select(uint32_t index);  /* 1 if queued or already selected. */

/* OGSettings only. This function always continues into photo_service_tick. */
int sound_tick(void *service, uint32_t now);
/* Only the menu thread posts or cancels. The running service consumes. */
uint32_t sound_preview(uint32_t index);
void sound_preview_cancel(void);
int sound_preview_valid(uint32_t token);
#endif
