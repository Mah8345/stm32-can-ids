#ifndef IDS_H
#define IDS_H

#include <stdint.h>

/* IDs are oldest first. The payload belongs to the newest frame. */
void IDS_EncodeInputs(const uint32_t can_ids[7], const uint8_t payload[8],
                      float ids_input[7][29], float payload_input[8][8]);

/* Returns 0 for normal, 1 for attack, or -1 for an invalid probability. */
int IDS_Classify(float probability);

#endif
