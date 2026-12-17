#if defined(LT_RTL8710B) && LT_RTL8710B
#include <libretiny.h>
#include <sdk_private.h>

// Workaround for LibreTiny v1.13.0 regression on realtek-ambz (RTL8710B):
// SerialClass::begin() runs beginPrivate() (enabling UART_RxCmd + RUART_IER_ERBI)
// BEFORE configure() (which calls UART_Init() and clears DLH_INTCR / RX enable).
// Re-enabling RX + ERBI on UART0 after UART setup restores hardware UART0 RX.
void ac_hi_rtl8710b_fix_uart0_rx(void) {
  UART_RxCmd(UART0_DEV, ENABLE);
  UART_INTConfig(UART0_DEV, RUART_IER_ERBI, ENABLE);
}
#endif
