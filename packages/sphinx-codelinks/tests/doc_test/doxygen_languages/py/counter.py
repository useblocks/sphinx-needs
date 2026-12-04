"""!
@file
@brief The pulse counter.
"""


## @brief Count the pulses of an encoder.
#  @satisfies REQ_COUNT
class Counter:
    def add(self, edge: int) -> None:
        """! Add one pulse.

        @param edge The edge that was seen.
        """
