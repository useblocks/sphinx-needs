/** @defgroup io Input and output */

/**
 * @brief Reset the outputs.
 * @ingroup io
 * @satisfies REQ_IO
 * @verifies TEST_IO
 */
void Reset(void);

/** @brief Reset the inputs. */
void reset(void);

/**
 * @brief Read the inputs.
 * @need_id DD_TWICE
 */
void io_read(void);

/**
 * @brief Write the outputs.
 * @need_id DD_TWICE
 */
void io_write(void);

/**
 * @brief Poll the inputs.
 * @satisfies REQ_IO
 * @verifies TEST_IO
 */
void io_poll(void);

/**
 * @brief Toggle an output.
 * @satisfies
 */
void io_toggle(void);

/**
 * @brief Name the pins.
 * @need_id dd_lower
 */
void io_pins(void);

/** @satisfies REQ_IO */
struct io_port;
