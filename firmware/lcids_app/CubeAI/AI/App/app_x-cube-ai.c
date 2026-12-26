/**
  ******************************************************************************
  * @file    app_x-cube-ai.c
  * @author  STM32Cube AI Studio code generator
  * @brief   AI program body
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */


#ifdef __cplusplus
 extern "C" {
#endif

/* Dependencies --------------------------------------------------------------*/

#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <inttypes.h>
#include <string.h>
#include "app_x-cube-ai.h"
#include "bsp_ai.h"
#include "stai.h"
#include "aiTestUtility.h"

/* USER CODE BEGIN includes */
#include "ids.h"
#include "test_samples.h"
#include "main.h"
/* USER CODE END includes */

/* Storage -------------------------------------------------------------------*/

#if defined ( __ICCARM__ )
#define AI_FLASH   _Pragma("location=\"AI_FLASH\"")
#define AI_CCMRAM   _Pragma("location=\"AI_CCMRAM\"")
#define AI_RAM   _Pragma("location=\"AI_RAM\"")
#define AI_RAM2   _Pragma("location=\"AI_RAM2\"")
#elif defined ( __ARMCC_VERSION ) && ( __ARMCC_VERSION >= 6010050 )
/* Arm Compiler 6 keeps a variable placed in a named section in an initialised (RW) section, even without
 * initializer, unless the section name starts with ".bss.": the buffer would then have content in the image
 * and be restored by the C library start-up from a RAM load region that a power-down erases. */
#define AI_FLASH   __attribute__((section(".AI_FLASH")))
#define AI_CCMRAM   __attribute__((section(".bss.AI_CCMRAM")))
#define AI_RAM   __attribute__((section(".bss.AI_RAM")))
#define AI_RAM2   __attribute__((section(".bss.AI_RAM2")))
#elif defined ( __CC_ARM ) || ( __GNUC__ )
#define AI_FLASH   __attribute__((section(".AI_FLASH")))
#define AI_CCMRAM   __attribute__((section(".AI_CCMRAM")))
#define AI_RAM   __attribute__((section(".AI_RAM")))
#define AI_RAM2   __attribute__((section(".AI_RAM2")))
#endif
/* Input defs ----------------------------------------------------------------*/

/**STAI_ALIGNED(32)
static uint8_t data_in_1[STAI_NETWORK_IN_1_SIZE_BYTES];
STAI_ALIGNED(32)
static uint8_t data_in_2[STAI_NETWORK_IN_2_SIZE_BYTES];

// Array to store the data of the input tensor
stai_ptr data_ins[] = {
	data_in_1,
	data_in_2
};
*/
/* Output defs ---------------------------------------------------------------*/

/**STAI_ALIGNED(32)
static uint8_t data_out_1[STAI_NETWORK_OUT_1_SIZE_BYTES];

// c-array to store the data of the output tensor
stai_ptr data_outs[] = {
	data_out_1
};
*/
/* Global byte buffer to save instantiated C-model network context */
STAI_NETWORK_CONTEXT_DECLARE(network_context, STAI_NETWORK_CONTEXT_SIZE)

/* Activations buffers -------------------------------------------------------*/
STAI_ALIGNED(32)
AI_CCMRAM
static uint8_t CCMRAM[STAI_NETWORK_ACTIVATION_1_SIZE_BYTES];

/* Global c-array to handle the activations buffer */
stai_ptr data_activations[] = { CCMRAM };

STAI_ALIGNED(32) static uint8_t states_1[4];
stai_ptr data_states[] = {
		states_1
};

/* Array of pointer to manage the model's input/output tensors */
static stai_size in_length, out_length;
static stai_ptr stai_input[STAI_NETWORK_IN_NUM];
static stai_ptr stai_output[STAI_NETWORK_OUT_NUM];

/* Runtime -------------------------------------------------------------------*/

static void check_runtime_status(stai_return_code status, const char *operation)
{
  if (status != STAI_SUCCESS)
  {
    LC_PRINT("AI %s failed: %s\r\n", operation, stai_get_return_code_name(status));
    Error_Handler();
  }
}

static void aiInit(void)
{
  check_runtime_status(stai_runtime_init(), "runtime init");
  check_runtime_status(user_stai_network_init(network_context), "network init");
  check_runtime_status(stai_network_set_activations(network_context, data_activations,
                                                   STAI_NETWORK_ACTIVATIONS_NUM),
                       "set activations");
  /* Both inputs and the output are preallocated in the activation buffer. */
  check_runtime_status(stai_network_get_inputs(network_context, stai_input, &in_length),
                       "get inputs");
  check_runtime_status(stai_network_get_outputs(network_context, stai_output, &out_length),
                       "get outputs");
}

static void aiDeinit(void)
{
  check_runtime_status(stai_network_deinit(network_context), "network deinit");
  check_runtime_status(stai_runtime_deinit(), "runtime deinit");
}

/*
 * Run inference
 */
stai_return_code aiRun() {
  stai_return_code ret_code;

  /** Profiling code to calculate the inference time of the model. You can remove it if not needed */
  static uint32_t inference_nb = 0;
  static uint32_t total_cycles = 0;
  uint32_t start_tick, end_tick, end_dwt = 0;
  struct dwtTime t;
  cyclesCounterInit();

  LC_PRINT("---- Inference number %" PRIu32 " ----\r\n", inference_nb);
  LC_PRINT("Results for network \"%s\"\r\nRunning...\r\n", STAI_NETWORK_MODEL_NAME);
  cyclesCounterStart();
  start_tick = HAL_GetTick();


  /* Perform the inference */
  ret_code = stai_network_run(network_context, STAI_MODE_SYNC);
  if (ret_code != STAI_SUCCESS) {
      LC_PRINT("Inference failed with error code %s\r\n", stai_get_return_code_name(ret_code));
  };
  /** End of inference */

  /** Continue profiling */
  end_dwt = cyclesCounterEnd();
  total_cycles += end_dwt;
  end_tick = HAL_GetTick();
  dwtCyclesToTime(end_dwt, &t);

  LC_PRINT(" duration DWT    : %d.%03d ms\r\n", t.s * 1000 + t.ms, t.us);
  LC_PRINT(" duration SysTick: %" PRIu32" ms\r\n", end_tick - start_tick);
  LC_PRINT(" CPU cycles      : %" PRIu32 "\r\n", end_dwt);
  LC_PRINT(" CPU cycles (avg): %" PRIu32 "\r\n", total_cycles / ++inference_nb);

  return ret_code;
}

/* Hooks ---------------------------------------------------------------------*/

int acquire_and_process_data()
{
  /* USER CODE BEGIN acquire_and_process_data */
  const TestSample *sample = TestSamples_Next();
  LC_PRINT(" Fuzzy window: %s\r\n", sample->description);
  float (*ids_input)[29] = (float (*)[29])stai_input[0];
  float (*payload_input)[8] = (float (*)[8])stai_input[1];

  /* Inference reuses the tensor memory, so refill both inputs on every call. */
  IDS_EncodeInputs(sample->can_ids, sample->payload, ids_input, payload_input);
  return 0;
  /* USER CODE END acquire_and_process_data */
}

int post_process()
{
  /* USER CODE BEGIN post_process */
  float probability;
  memcpy(&probability, stai_output[0], sizeof probability);
  int prediction = IDS_Classify(probability);
  if (prediction < 0)
  {
    LC_PRINT(" Invalid attack probability\r\n");
    return -1;
  }

  /* The normal test window scores around 1e-16; LC_PRINT lacks %e. */
  LC_PRINT(" Attack probability: %.18f\r\n", (double)probability);
  return prediction;
  /* USER CODE END post_process */
}



/* One inference per call from the main application loop. */
static void main_loop(void) {
  /* USER CODE BEGIN main_loop */
  if (acquire_and_process_data() == 0 && aiRun() == STAI_SUCCESS)
  {
    int prediction = post_process();
    if (prediction >= 0)
    {
      LC_PRINT(" Classification: %s (%d)\r\n",
               prediction ? "ATTACK" : "NORMAL", prediction);
    }
  }
  LC_PRINT(" Sleep for 5s...\r\n");
  HAL_Delay(5000);
  /* USER CODE END main_loop */
}

/* AI Application lifecycle ----------------------------------------------------------*/
void STM32CubeAI_Studio_AI_Init(void)
{
    aiInit();
    /* USER CODE BEGIN init */

    /* USER CODE END init */
}

void STM32CubeAI_Studio_AI_Process(void)
{
    main_loop();
}

void STM32CubeAI_Studio_AI_Deinit(void)
{
    aiDeinit();
}

#ifdef __cplusplus
}
#endif
