/** @brief Open the contactor. */
void contactor_open(void);

#ifdef VARIANT_A
/** @brief Close the contactor through the pre-charge relay. */
void contactor_close(void);
#else
/** @brief Close the contactor directly. */
void contactor_close(void);
#endif
