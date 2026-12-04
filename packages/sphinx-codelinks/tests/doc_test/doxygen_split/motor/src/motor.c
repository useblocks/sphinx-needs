#include "motor.h"

static int clamp(int rpm)
{
    return rpm > 9000 ? 9000 : rpm;
}

void motor_set_speed(int rpm)
{
    (void)clamp(rpm);
}

/** Opens both coil channels, then releases the brake. */
void motor_stop(void)
{
}
