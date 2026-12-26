#include "ids.h"

void IDS_EncodeInputs(const uint32_t can_ids[7], const uint8_t payload[8],
                      float ids_input[7][29], float payload_input[8][8])
{
  /* Match the MSB-first bit order used by WindowDataset in preprocess.py. */
  for (unsigned row = 0; row < 7; ++row)
  {
    for (unsigned col = 0; col < 29; ++col)
    {
      uint32_t mask = 1U << (28U - col);
      ids_input[row][col] = (can_ids[row] & mask) ? 1.0f : 0.0f;
    }
  }

  for (unsigned row = 0; row < 8; ++row)
  {
    for (unsigned col = 0; col < 8; ++col)
    {
      uint32_t mask = 1U << (7U - col);
      payload_input[row][col] = (payload[row] & mask) ? 1.0f : 0.0f;
    }
  }
}

int IDS_Classify(float probability)
{
  if (!(probability >= 0.0f && probability <= 1.0f))
  {
    return -1;
  }
  return probability >= 0.5f;
}
