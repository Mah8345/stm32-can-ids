#include "test_samples.h"

/* Fuzzy_dataset validation windows, oldest ID first. */
static const TestSample windows[] = {
  {
    {0x260, 0x2A0, 0x329, 0x2C0, 0x545, 0x430, 0x4B1},
    {0x29, 0x27, 0x27, 0x23, 0x00, 0x00, 0x00, 0x9A},
    "2063456 (expected NORMAL)"
  },
  {
    {0x4F0, 0x350, 0x690, 0x130, 0x131, 0x140, 0x3B5},
    {0x0A, 0x03, 0xF8, 0x4A, 0xF8, 0x21, 0xA6, 0x43},
    "2067391 (expected ATTACK)"
  }
};

const TestSample *TestSamples_Next(void)
{
  static unsigned index = 0;
  const TestSample *sample = &windows[index];
  index = (index + 1U) % (sizeof windows / sizeof windows[0]);
  return sample;
}
