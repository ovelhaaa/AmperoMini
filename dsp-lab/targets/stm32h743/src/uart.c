#include "uart.h"

#include "registers.h"
#include "system.h"

#define UART_TIMEOUT_CYCLES 48000000u /* about 100 ms at 480 MHz */

static bool s_ready = false;
static uint32_t s_pclk2 = AMP_CLOCK_HSI_HZ;

static bool wait_flag(uint32_t mask, uint32_t timeout_cycles)
{
    uint32_t start = dwt_cycles();

    while ((USART1_ISR & mask) == 0u) {
        if ((uint32_t)(dwt_cycles() - start) > timeout_cycles) {
            return false;
        }
    }
    return true;
}

void uart_init(void)
{
    uint32_t pclk2;
    uint32_t divider;
    uint32_t guard;

    s_ready = false;

    /* GPIOA and USART1 kernel clocks. */
    RCC_AHB4ENR |= RCC_AHB4ENR_GPIOAEN;
    (void)RCC_AHB4ENR;
    RCC_APB2ENR |= RCC_APB2ENR_USART1EN;
    (void)RCC_APB2ENR;

    /* PA9 and PA10 as AF7 (USART1), push-pull, high speed, pull-up. */
    GPIOA_MODER = (GPIOA_MODER & ~((3u << (9u * 2u)) | (3u << (10u * 2u)))) |
                  (GPIO_MODE_AF << (9u * 2u)) |
                  (GPIO_MODE_AF << (10u * 2u));
    GPIOA_OTYPER &= ~((1u << 9u) | (1u << 10u));
    GPIOA_OSPEEDR = (GPIOA_OSPEEDR & ~((3u << (9u * 2u)) | (3u << (10u * 2u)))) |
                    (GPIO_OSPEED_HIGH << (9u * 2u)) |
                    (GPIO_OSPEED_HIGH << (10u * 2u));
    GPIOA_PUPDR = (GPIOA_PUPDR & ~((3u << (9u * 2u)) | (3u << (10u * 2u)))) |
                  (GPIO_PULL_UP << (9u * 2u)) |
                  (GPIO_PULL_UP << (10u * 2u));
    GPIOA_AFR1 = (GPIOA_AFR1 & ~((0xFu << 4u) | (0xFu << 8u))) |
                 (GPIO_AF7_USART1 << 4u) |
                 (GPIO_AF7_USART1 << 8u);

    pclk2 = g_clock.pclk2_hz;
    if (pclk2 == 0u) {
        pclk2 = AMP_CLOCK_HSI_HZ;
    }
    s_pclk2 = pclk2;

    /* 16x oversampling, 8 data bits, no parity, 1 stop bit. */
    USART1_CR1 = 0u;
    USART1_CR2 = 0u;
    USART1_CR3 = 0u;
    divider = (pclk2 + 57600u) / 115200u;
    if (divider < 16u) {
        divider = 16u;
    }
    USART1_BRR = divider;
    USART1_ICR = 0xFFFFFFFFu;

    USART1_CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;

    /* Wait for the transmitter/receiver to acknowledge, bounded. */
    for (guard = 0u; guard < 1000000u; ++guard) {
        if ((USART1_ISR & (USART_ISR_TEACK | USART_ISR_REACK)) ==
            (USART_ISR_TEACK | USART_ISR_REACK)) {
            break;
        }
    }
    if ((USART1_ISR & (USART_ISR_TEACK | USART_ISR_REACK)) !=
        (USART_ISR_TEACK | USART_ISR_REACK)) {
        return;
    }

    s_ready = true;
}

bool uart_is_ready(void)
{
    return s_ready;
}

uint32_t uart_pclk2_hz(void)
{
    return s_pclk2;
}

bool uart_write_byte(uint8_t value)
{
    if (!s_ready) {
        return false;
    }
    if (!wait_flag(USART_ISR_TXE, UART_TIMEOUT_CYCLES)) {
        return false;
    }
    USART1_TDR = value;
    return true;
}

bool uart_write(const void *data, uint32_t length)
{
    const uint8_t *bytes = (const uint8_t *)data;
    uint32_t index;

    if (!s_ready) {
        return false;
    }
    for (index = 0u; index < length; ++index) {
        if (!uart_write_byte(bytes[index])) {
            return false;
        }
    }
    return true;
}

bool uart_rx_ready(void)
{
    return s_ready && ((USART1_ISR & USART_ISR_RXNE) != 0u);
}

bool uart_read_byte(uint8_t *value)
{
    if (!s_ready) {
        return false;
    }
    if ((USART1_ISR & USART_ISR_RXNE) == 0u) {
        if ((USART1_ISR & USART_ISR_ORE) != 0u) {
            USART1_ICR = USART_ICR_ORECF;
        }
        return false;
    }
    *value = (uint8_t)(USART1_RDR & 0xFFu);
    return true;
}

void uart_drain(void)
{
    uint8_t ignored;
    uint32_t guard = 0u;

    while ((USART1_ISR & USART_ISR_RXNE) != 0u && guard++ < 4096u) {
        (void)uart_read_byte(&ignored);
    }
    if ((USART1_ISR & USART_ISR_ORE) != 0u) {
        USART1_ICR = USART_ICR_ORECF;
    }
}

void uart_flush(void)
{
    if (!s_ready) {
        return;
    }
    (void)wait_flag(USART_ISR_TC, UART_TIMEOUT_CYCLES);
}
