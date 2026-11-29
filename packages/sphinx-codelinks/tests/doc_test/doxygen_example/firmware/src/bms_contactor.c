#include "bms_contactor.h"

static void drive_coils(uint8_t level)
{
    (void)level;
}

uint32_t bms_contactor_open(uint32_t now_ms)
{
    drive_coils(0U);
    return now_ms;
}
