#ifndef MOTOR_H
#define MOTOR_H

/**
 * @defgroup motor Motor control
 * @satisfies [REQ_SPEED, REQ_STOP]
 * The motor's speed loop and its stop paths.
 * @{
 */

/**
 * @defgroup motor_speed Speed loop
 * @{
 */

/**
 * @brief Set the target speed.
 * @param rpm Revolutions per minute; negative values reverse.
 * @satisfies REQ_SPEED
 */
void motor_set_speed(int rpm);

/** @} */

/**
 * @brief Stop the motor at once.
 * @need_id DD_MOTOR_STOP_PINNED
 * @satisfies [REQ_STOP,
 *             REQ_STOP_TIME]
 * @warning Releases the brake only after the coils are off.
 */
void motor_stop(void);

/**
 * @brief Brake with regeneration.
 *
 * Feeds the braking energy back into the battery.
 */
void motor_brake(void);

/** @} */

#endif
