/*
 * Polled USART1 driver: PA9 = TX, PA10 = RX, 115200 8N1, no flow control.
 */
#ifndef AMP_UART_H
#define AMP_UART_H

#include <stdbool.h>
#include <stdint.h>

void uart_init(void);
bool uart_is_ready(void);
uint32_t uart_pclk2_hz(void);

bool uart_write(const void *data, uint32_t length);
bool uart_write_byte(uint8_t value);
bool uart_read_byte(uint8_t *value);
bool uart_rx_ready(void);
void uart_drain(void);
void uart_flush(void);

#endif /* AMP_UART_H */
