#ifndef TEST_SAMPLES_H
#define TEST_SAMPLES_H

#include <stdint.h>

typedef struct
{
  uint32_t can_ids[7];
  uint8_t payload[8];
  const char *description;
} TestSample;

const TestSample *TestSamples_Next(void);

#endif
