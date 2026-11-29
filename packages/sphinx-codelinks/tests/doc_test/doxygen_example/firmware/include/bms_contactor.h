#include <stdint.h>

/**
 * @defgroup bms_contactor High-Voltage Contactor Actuator
 * @ingroup bms_cell_protection
 * @satisfies ARCH_CONTACTOR_ACTUATOR
 * Drives the two coil channels of the main contactor.
 * @{
 */

/**
 * @brief De-energise both coil channels within 10 ms of the open command.
 *
 * Both channels are written in the same call, so the measured reaction
 * is the call itself.
 *
 * @param[in] now_ms Current time in milliseconds.
 * @return Time at which the coils were released, in ms.
 * @satisfies SWREQ_CONTACTOR_DEENERGISE
 */
uint32_t bms_contactor_open(uint32_t now_ms);

/** @} */
