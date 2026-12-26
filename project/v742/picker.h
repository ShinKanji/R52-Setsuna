#pragma once

/* FW 1.3.2 photo menu. Opening returns 1 for success, 0 if not admitted. */
const char *snd_picker_title(void);
const char *snd_picker_value(void);
int snd_picker_start(void);

/* Private photo UI branch adapters. */
void snd_picker_changed(void);
void snd_picker_depart(void);
