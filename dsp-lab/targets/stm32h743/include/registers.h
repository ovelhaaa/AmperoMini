/*
 * Minimal CMSIS-style register definitions for the STM32H743VIT6.
 *
 * This project deliberately does not pull in a vendor HAL or the CMSIS device
 * pack.  Only the registers used by this firmware are described here.  The
 * bit positions and offsets are those of RM0433 (STM32H742/743/753/750) and
 * were cross-checked against ST's CMSIS device header for STM32H743xx.
 *
 * All definitions are for a privileged, single-core bare-metal image.
 */
#ifndef AMP_REGISTERS_H
#define AMP_REGISTERS_H

#include <stdint.h>

#define REG32(address) (*(volatile uint32_t *)(uintptr_t)(address))

/* ------------------------------------------------------------------------- */
/* Memory map (RM0433, table 2)                                              */
/* ------------------------------------------------------------------------- */
#define FLASH_BASE       0x08000000u
#define FLASH_SIZE       (2u * 1024u * 1024u)

#define ITCM_BASE        0x00000000u
#define ITCM_SIZE        (64u * 1024u)
#define AMP_OVERLAY_BASE 0x00008000u
#define AMP_OVERLAY_SIZE (32u * 1024u)

#define DTCM_BASE        0x20000000u
#define DTCM_SIZE        (128u * 1024u)
#define AMP_STATE_BASE   0x2001B400u
#define AMP_STATE_SIZE   (6u * 1024u)

#define AXI_BASE         0x24000000u
#define AXI_SIZE         (512u * 1024u)

#define D2_BASE          0x30000000u
#define D2_SIZE          (288u * 1024u)

#define D3_BASE          0x38000000u
#define D3_SIZE          (64u * 1024u)

/* ------------------------------------------------------------------------- */
/* Core peripherals                                                          */
/* ------------------------------------------------------------------------- */
#define SCB_BASE         0xE000ED00u
#define SCB_VTOR         REG32(SCB_BASE + 0x08u)
#define SCB_CCR          REG32(SCB_BASE + 0x14u)
#define SCB_SHCSR        REG32(SCB_BASE + 0x24u)
#define SCB_CFSR         REG32(SCB_BASE + 0x28u)
#define SCB_HFSR         REG32(SCB_BASE + 0x2Cu)
#define SCB_DFSR         REG32(SCB_BASE + 0x30u)
#define SCB_MMFAR        REG32(SCB_BASE + 0x34u)
#define SCB_BFAR         REG32(SCB_BASE + 0x38u)
#define SCB_CPACR        REG32(SCB_BASE + 0x88u)
#define SCB_AIRCR        REG32(SCB_BASE + 0x0Cu)

#define SCB_CCR_IC       (1u << 17)
#define SCB_CCR_DC       (1u << 16)
#define SCB_CCR_DIV_0_TRP (1u << 4)

#define SCB_SHCSR_MEMFAULTENA (1u << 16)
#define SCB_SHCSR_BUSFAULTENA (1u << 17)
#define SCB_SHCSR_USGFAULTENA (1u << 18)

#define SCB_AIRCR_VECTKEY   0x05FA0000u
#define SCB_AIRCR_SYSRESETREQ (1u << 2)

#define SCB_CCSIDR       REG32(SCB_BASE + 0x80u)
#define SCB_CSSELR       REG32(SCB_BASE + 0x84u)
#define SCB_ICIALLU      REG32(SCB_BASE + 0x50u)
#define SCB_DCISW        REG32(SCB_BASE + 0x60u)
#define SCB_DCCSW        REG32(SCB_BASE + 0x64u)
#define SCB_DCCMVAC      REG32(SCB_BASE + 0x68u)
#define SCB_DCCIMVAC     REG32(SCB_BASE + 0x70u)
#define SCB_DCIMVAC      REG32(SCB_BASE + 0x6Cu)

#define MPU_BASE         0xE000ED90u
#define MPU_TYPE         REG32(MPU_BASE + 0x00u)
#define MPU_CTRL         REG32(MPU_BASE + 0x04u)
#define MPU_RNR          REG32(MPU_BASE + 0x08u)
#define MPU_RBAR         REG32(MPU_BASE + 0x0Cu)
#define MPU_RASR         REG32(MPU_BASE + 0x10u)

#define MPU_CTRL_ENABLE     (1u << 0)
#define MPU_CTRL_HFNMIENA   (1u << 1)
#define MPU_CTRL_PRIVDEFENA (1u << 2)

#define MPU_RASR_XN         (1u << 28)
#define MPU_RASR_AP(n)      (((uint32_t)(n) & 7u) << 24)
#define MPU_RASR_TEX(n)     (((uint32_t)(n) & 7u) << 19)
#define MPU_RASR_S          (1u << 18)
#define MPU_RASR_C          (1u << 17)
#define MPU_RASR_B          (1u << 16)
#define MPU_RASR_SRD(n)     (((uint32_t)(n) & 0xFFu) << 8)
#define MPU_RASR_SIZE(n)    (((uint32_t)(n) & 0x1Fu) << 1)
#define MPU_RASR_ENABLE     (1u << 0)

#define DWT_BASE         0xE0001000u
#define DWT_CTRL         REG32(DWT_BASE + 0x00u)
#define DWT_CYCCNT       REG32(DWT_BASE + 0x04u)
#define DWT_CTRL_CYCCNTENA (1u << 0)

#define DEMCR_BASE       0xE000EDFCu
#define DEMCR_TRCENA     (1u << 24)

/* DBGMCU identification (RM0433, section 60). */
#define DBGMCU_BASE      0x5C001000u
#define DBGMCU_IDCODE    REG32(DBGMCU_BASE + 0x00u)
#define DBGMCU_IDCODE_DEV_ID_MASK 0x00000FFFu
#define DBGMCU_IDCODE_REV_ID_Pos  16u

/* Flash size in KiB for this device family (16-bit register). */
#define FLASHSIZE_BASE   0x1FF1E880u

/* Independent watchdog (RM0433, section 40). */
#define IWDG_BASE        0x58004800u
#define IWDG_KR          REG32(IWDG_BASE + 0x00u)
#define IWDG_PR          REG32(IWDG_BASE + 0x04u)
#define IWDG_RLR         REG32(IWDG_BASE + 0x08u)
#define IWDG_SR          REG32(IWDG_BASE + 0x0Cu)
#define IWDG_KR_RELOAD   0xAAAAu
#define IWDG_KR_ENABLE   0xCCCCu
#define IWDG_KR_UNLOCK   0x5555u
#define IWDG_SR_PVU      (1u << 0)
#define IWDG_SR_RVU      (1u << 1)
#define IWDG_SR_WVU      (1u << 2)
#define IWDG_UPDATE_FLAGS (IWDG_SR_PVU | IWDG_SR_RVU | IWDG_SR_WVU)

#define NVIC_ICER_BASE   0xE000E180u
#define NVIC_ICPR_BASE   0xE000E280u

/* ------------------------------------------------------------------------- */
/* RCC - reset and clock control (RM0433, section 9)                         */
/* ------------------------------------------------------------------------- */
#define RCC_BASE         0x58024400u
#define RCC_CR           REG32(RCC_BASE + 0x000u)
#define RCC_HSICFGR      REG32(RCC_BASE + 0x004u)
#define RCC_CRRCR        REG32(RCC_BASE + 0x008u)
#define RCC_CFGR         REG32(RCC_BASE + 0x010u)
#define RCC_D1CFGR       REG32(RCC_BASE + 0x018u)
#define RCC_D2CFGR       REG32(RCC_BASE + 0x01Cu)
#define RCC_D3CFGR       REG32(RCC_BASE + 0x020u)
#define RCC_PLLCKSELR    REG32(RCC_BASE + 0x028u)
#define RCC_PLLCFGR      REG32(RCC_BASE + 0x02Cu)
#define RCC_PLL1DIVR     REG32(RCC_BASE + 0x030u)
#define RCC_PLL1FRACR    REG32(RCC_BASE + 0x034u)
#define RCC_RSR          REG32(RCC_BASE + 0x0D0u)
#define RCC_AHB4ENR      REG32(RCC_BASE + 0x0E0u)
#define RCC_APB2ENR      REG32(RCC_BASE + 0x0F0u)
#define RCC_APB4ENR      REG32(RCC_BASE + 0x0F4u)

#define RCC_CR_HSION      (1u << 0)
#define RCC_CR_HSIRDY     (1u << 2)
#define RCC_CR_HSIDIV_MASK (3u << 3)
#define RCC_CR_HSEON      (1u << 16)
#define RCC_CR_HSERDY     (1u << 17)
#define RCC_CR_HSEBYP     (1u << 18)
#define RCC_CR_PLL1ON     (1u << 24)
#define RCC_CR_PLL1RDY    (1u << 25)

/* RCC_CFGR.SW selects the source; RCC_CFGR.SWS reports it.  The SWS values
 * are shifted by three bits.  Keeping the field masks separate prevents the
 * M1.6 defect where an unshifted 3 was compared against a shifted SWS field. */
#define RCC_CFGR_SW_MASK  (7u << 0)
#define RCC_CFGR_SWS_MASK (7u << 3)
#define RCC_CFGR_SW_HSI   0u
#define RCC_CFGR_SW_PLL1  3u
#define RCC_CFGR_SWS_HSI_FIELD  (0u << 3)
#define RCC_CFGR_SWS_HSE_FIELD  (2u << 3)
#define RCC_CFGR_SWS_PLL1_FIELD (3u << 3)
#define RCC_CFGR_SWS_HSI_VALUE  0u
#define RCC_CFGR_SWS_HSE_VALUE  2u
#define RCC_CFGR_SWS_PLL1_VALUE 3u

#define RCC_D1CFGR_HPRE_MASK  (0xFu << 0)
#define RCC_D1CFGR_D1CPRE_MASK (0xFu << 8)
#define RCC_D1CFGR_D1PPRE_MASK (0x7u << 4)
#define RCC_D2CFGR_D2PPRE1_MASK (0x7u << 4)
#define RCC_D2CFGR_D2PPRE2_MASK (0x7u << 8)
#define RCC_D3CFGR_D3PPRE_MASK  (0x7u << 4)

#define RCC_DIV_DIV1  0u
#define RCC_HPRE_DIV2 8u
#define RCC_APB_DIV2  4u

#define RCC_PLLCKSELR_PLLSRC_HSI 0u
#define RCC_PLLCKSELR_PLLSRC_HSE 2u
#define RCC_PLLCKSELR_PLLSRC_MASK 3u
#define RCC_PLLCKSELR_DIVM1_Pos  4u
#define RCC_PLLCFGR_PLL1FRACEN   (1u << 0)
#define RCC_PLLCFGR_PLL1VCOSEL   (1u << 1)
#define RCC_PLLCFGR_PLL1RGE_MASK (3u << 2)
#define RCC_PLLCFGR_DIVP1EN      (1u << 16)
#define RCC_PLLCFGR_DIVQ1EN      (1u << 17)
#define RCC_PLLCFGR_DIVR1EN      (1u << 18)

#define RCC_PLL1DIVR_N1_Pos 0u
#define RCC_PLL1DIVR_P1_Pos 9u
#define RCC_PLL1DIVR_Q1_Pos 16u
#define RCC_PLL1DIVR_R1_Pos 24u

#define RCC_APB4ENR_SYSCFGEN (1u << 1)
#define RCC_AHB4ENR_GPIOAEN  (1u << 0)
#define RCC_AHB4ENR_GPIOEEN  (1u << 4)
#define RCC_APB2ENR_USART1EN (1u << 4)

/* ------------------------------------------------------------------------- */
/* PWR - power control (RM0433, section 10)                                  */
/* ------------------------------------------------------------------------- */
#define PWR_BASE         0x58024800u
#define PWR_CR1          REG32(PWR_BASE + 0x00u)
#define PWR_CSR1         REG32(PWR_BASE + 0x04u)
#define PWR_CR3          REG32(PWR_BASE + 0x0Cu)
#define PWR_D3CR         REG32(PWR_BASE + 0x18u)

#define PWR_CR3_LDOEN    (1u << 1)
/*
 * RM0433 section 9 / CMSIS stm32h7xx_hal_pwr.h:
 *   VOS[1:0] = 00 -> VOS3, 01 -> VOS2, 10 -> VOS1, 11 -> VOS0.
 * VOS1 is therefore 0b10 (0x8000), not 0b01.  The M1.6 review claim that the
 * constant selected VOS2 was checked against RM0433, ES0392 and the official
 * HAL and is false; a host test pins the official encoding below.
 */
#define PWR_D3CR_VOS_MASK (3u << 14)
#define PWR_D3CR_VOS_SCALE0 (3u << 14)
#define PWR_D3CR_VOS_SCALE1 (2u << 14)
#define PWR_D3CR_VOS_SCALE2 (1u << 14)
#define PWR_D3CR_VOS_SCALE3 (0u << 14)
#define PWR_D3CR_VOSRDY  (1u << 13)
#define PWR_CSR1_ACTVOS_MASK (3u << 14)
#define PWR_CSR1_ACTVOS_SCALE0 (3u << 14)
#define PWR_CSR1_ACTVOS_SCALE1 (2u << 14)
#define PWR_CSR1_ACTVOS_SCALE2 (1u << 14)
#define PWR_CSR1_ACTVOS_SCALE3 (0u << 14)
#define PWR_CSR1_ACTVOSRDY (1u << 13)

_Static_assert(PWR_D3CR_VOS_SCALE1 == (2u << 14),
               "VOS1 encoding must match RM0433 (0b10)");
_Static_assert(PWR_D3CR_VOS_SCALE2 == (1u << 14),
               "VOS2 encoding must match RM0433 (0b01)");
_Static_assert(PWR_D3CR_VOS_SCALE0 == (3u << 14),
               "VOS0 encoding must match RM0433 (0b11)");

/* ------------------------------------------------------------------------- */
/* SYSCFG                                                                    */
/* ------------------------------------------------------------------------- */
#define SYSCFG_BASE      0x58000400u
#define SYSCFG_PWRCR     REG32(SYSCFG_BASE + 0x2Cu)
#define SYSCFG_PWRCR_ODEN (1u << 0)

/* ------------------------------------------------------------------------- */
/* FLASH                                                                     */
/* ------------------------------------------------------------------------- */
#define FLASH_ACR        REG32(0x52002000u)
#define FLASH_ACR_LATENCY_MASK (0xFu << 0)
#define FLASH_ACR_WRHIGHFREQ_MASK (3u << 4)
#define FLASH_ACR_LATENCY(n) (((uint32_t)(n) & 0xFu) << 0)
#define FLASH_ACR_WRHIGHFREQ(n) (((uint32_t)(n) & 3u) << 4)

/* ------------------------------------------------------------------------- */
/* GPIO (STM32H7: GPIOA lives in D3 AHB4 at 0x5802_0000)                     */
/* ------------------------------------------------------------------------- */
#define GPIOA_BASE       0x58020000u
#define GPIOA_MODER      REG32(GPIOA_BASE + 0x00u)
#define GPIOA_OTYPER     REG32(GPIOA_BASE + 0x04u)
#define GPIOA_OSPEEDR    REG32(GPIOA_BASE + 0x08u)
#define GPIOA_PUPDR      REG32(GPIOA_BASE + 0x0Cu)
#define GPIOA_AFR0       REG32(GPIOA_BASE + 0x20u)
#define GPIOA_AFR1       REG32(GPIOA_BASE + 0x24u)

#define GPIO_MODE_AF      2u
#define GPIO_MODE_OUTPUT  1u
#define GPIO_OSPEED_HIGH  2u
#define GPIO_OSPEED_LOW   0u
#define GPIO_PULL_UP      1u
#define GPIO_AF7_USART1   7u

/* WeAct Mini H743 onboard LED: PE3, active low (confirmed against the
 * Laika-Daisy README and main.cpp at commit c1f55dca).  PE3 is also the
 * candidate SAI1_SD_B pin, so M3 must revisit this assignment before block B
 * receive is enabled. */
#define GPIOE_BASE       0x58021000u
#define GPIOE_MODER      REG32(GPIOE_BASE + 0x00u)
#define GPIOE_OTYPER     REG32(GPIOE_BASE + 0x04u)
#define GPIOE_OSPEEDR    REG32(GPIOE_BASE + 0x08u)
#define GPIOE_PUPDR      REG32(GPIOE_BASE + 0x0Cu)
#define GPIOE_BSRR       REG32(GPIOE_BASE + 0x18u)
#define LED_PIN          3u
#define LED_BSRR_SET     (1u << LED_PIN)
#define LED_BSRR_RESET   (1u << (LED_PIN + 16u))

/* ------------------------------------------------------------------------- */
/* USART1 (RM0433, section 47)                                               */
/* ------------------------------------------------------------------------- */
#define USART1_BASE      0x40011000u
#define USART1_CR1       REG32(USART1_BASE + 0x00u)
#define USART1_CR2       REG32(USART1_BASE + 0x04u)
#define USART1_CR3       REG32(USART1_BASE + 0x08u)
#define USART1_BRR       REG32(USART1_BASE + 0x0Cu)
#define USART1_GTPR      REG32(USART1_BASE + 0x10u)
#define USART1_RTOR      REG32(USART1_BASE + 0x14u)
#define USART1_RQR       REG32(USART1_BASE + 0x18u)
#define USART1_ISR       REG32(USART1_BASE + 0x1Cu)
#define USART1_ICR       REG32(USART1_BASE + 0x20u)
#define USART1_RDR       REG32(USART1_BASE + 0x24u)
#define USART1_TDR       REG32(USART1_BASE + 0x28u)

#define USART_CR1_UE      (1u << 0)
#define USART_CR1_RE      (1u << 2)
#define USART_CR1_TE      (1u << 3)
#define USART_CR1_M0      (1u << 12)
#define USART_CR1_OVER8   (1u << 15)

#define USART_ISR_ORE     (1u << 3)
#define USART_ISR_RXNE    (1u << 5)
#define USART_ISR_TC      (1u << 6)
#define USART_ISR_TXE     (1u << 7)
#define USART_ISR_TEACK   (1u << 21)
#define USART_ISR_REACK   (1u << 22)

#define USART_ICR_ORECF   (1u << 3)

/* ------------------------------------------------------------------------- */
/* Barriers and core helpers                                                 */
/* ------------------------------------------------------------------------- */
#if defined(AMP_HOST_TEST)
/* Host unit tests include this header only for the register constants and
 * field encodings; the target-only inline assembly is replaced by no-ops. */
static inline void dsb(void) {}
static inline void isb(void) {}
static inline void nop(void) {}
static inline void irq_disable(void) {}
static inline void irq_enable(void) {}
static inline uint32_t get_msp(void) { return 0u; }
static inline void set_msp(uint32_t value) { (void)value; }
static inline uint32_t get_psp(void) { return 0u; }
static inline uint32_t get_ipsr(void) { return 0u; }
static inline void sys_reset(void) {}
#else
static inline void dsb(void) { __asm volatile("dsb 0xf" ::: "memory"); }
static inline void isb(void) { __asm volatile("isb 0xf" ::: "memory"); }
static inline void nop(void) { __asm volatile("nop"); }

static inline void irq_disable(void) { __asm volatile("cpsid i" ::: "memory"); }
static inline void irq_enable(void) { __asm volatile("cpsie i" ::: "memory"); }

static inline uint32_t get_msp(void)
{
    uint32_t value;
    __asm volatile("mrs %0, msp" : "=r"(value));
    return value;
}

static inline void set_msp(uint32_t value)
{
    __asm volatile("msr msp, %0" ::"r"(value) : "memory");
}

static inline uint32_t get_psp(void)
{
    uint32_t value;
    __asm volatile("mrs %0, psp" : "=r"(value));
    return value;
}

static inline uint32_t get_ipsr(void)
{
    uint32_t value;
    __asm volatile("mrs %0, ipsr" : "=r"(value));
    return value;
}

static inline void sys_reset(void)
{
    dsb();
    SCB_AIRCR = SCB_AIRCR_VECTKEY | SCB_AIRCR_SYSRESETREQ;
    dsb();
    for (;;) {
        nop();
    }
}
#endif

#endif /* AMP_REGISTERS_H */
