#!/usr/bin/env bash
# The DWIN driver's shutdown knob reader, run on the PC: the whole of
# dwin_uart.c compiled against stubs for the MCU, so the real shutdown hook,
# interrupt handler and tasks run. Run from anywhere; needs gcc. Exits non-zero
# if a value is wrong. A first argument names another dwin_uart.c to test.
set -euo pipefail

SRC="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)/firmware/kalico-dwin/src/stm32/dwin_uart.c}"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT

{
    cat <<'C'
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CONFIG_CLOCK_FREQ 72000000
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(a[0]))
#define DIV_ROUND_CLOSEST(n, d) (((n) + (d) / 2) / (d))
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
#define DECL_CONSTANT_STR(name, value)
#define DECL_COMMAND(func, format)
#define DECL_COMMAND_FLAGS(func, flags, format)
#define DECL_TASK(func)
#define DECL_SHUTDOWN(func)

static struct { uint32_t SR, DR, BRR, CR1; } usart3;
#define USART3 (&usart3)
#define USART3_IRQn 0
enum { USART_SR_ORE = 1 << 3, USART_SR_IDLE = 1 << 4, USART_SR_RXNE = 1 << 5,
       USART_SR_TXE = 1 << 7 };
enum { USART_CR1_RE = 1 << 2, USART_CR1_TE = 1 << 3, USART_CR1_IDLEIE = 1 << 4,
       USART_CR1_RXNEIE = 1 << 5, USART_CR1_TXEIE = 1 << 7,
       USART_CR1_UE = 1 << 13 };
#define USART_BRR_DIV_Mantissa_Pos 4
#define USART_BRR_DIV_Fraction_Pos 0

#define GPIO(port, num) 0
#define GPIO_FUNCTION(fn) 0
static uint8_t pins[3];
struct gpio_in { int n; };
static struct gpio_in gpio_in_setup(int pin, int pull_up) {
    return (struct gpio_in){pin};
}
static uint8_t gpio_in_read(struct gpio_in g) { return pins[g.n]; }
static void gpio_peripheral(int gpio, int mode, int pull_up) {}
static void enable_pclock(uint32_t periph) {}
static uint32_t get_pclock_frequency(uint32_t periph) { return 36000000; }
#define armcm_enable_irq(func, num, priority)
static void irq_disable(void) {}
static void irq_enable(void) {}

static uint32_t now_us;
static uint32_t timer_read_time(void) { return now_us; }
static uint32_t timer_from_us(uint32_t us) { return us; }
static int timer_is_before(uint32_t a, uint32_t b) { return (int32_t)(a - b) < 0; }
struct timer {
    uint_fast8_t (*func)(struct timer *);
    uint32_t waketime;
};
#define SF_RESCHEDULE 1
static void sched_add_timer(struct timer *t) {}

struct task_wake { uint8_t wake; };
static void sched_wake_task(struct task_wake *w) { w->wake = 1; }
static int sched_check_wake(struct task_wake *w) {
    int woken = w->wake;
    w->wake = 0;
    return woken;
}
static int shut_down;
static int sched_is_shutdown(void) { return shut_down; }
#define shutdown(message) abort()

static void *object;
#define oid_alloc(id, type, size) (object = calloc(1, size))
#define oid_lookup(id, type) (object)
#define command_decode_ptr(v) ((uint8_t *)(uintptr_t)(v))
// Counts the dwin_received messages and their bytes; other responses are left.
static int messages, received;
static void sendf(const char *format, ...) {
    if (strncmp(format, "dwin_received", 13))
        return;
    va_list args;
    va_start(args, format);
    (void)va_arg(args, int);
    received += va_arg(args, int);
    messages++;
    va_end(args);
}
C
    sed '/^#include/d' "$SRC"
    cat <<'C'

static int failures;
static void check(const char *what, int got, int want) {
    printf("%-34s %d%s\n", what, got, got == want ? "" : "  WRONG");
    failures += got != want;
}
// One pass of the MCU's task loop.
static void run_tasks(void) {
    dwin_task();
    dwin_knob_task();
}
static void enc(int s) {
    pins[0] = s & 1; pins[1] = s >> 1;
    for (int i = 0; i < 3; i++) run_tasks();
}
static void click_for(int level, int us) {
    pins[2] = level; run_tasks(); now_us += us; run_tasks();
}
static void uart_irq(uint32_t sr, uint8_t data) {
    usart3.SR = sr;
    usart3.DR = data;
    DWIN_USART_IRQHandler();
    for (int i = 0; i < 3; i++) run_tasks();
}
int main(void) {
    uint32_t config[] = {0, 115200};
    command_config_dwin(config);
    // The Aquila: pins a, b and click, all pulled up; the click is inverted.
    uint32_t knob[] = {0, 0, 1, 2, 7, 4};
    command_config_dwin_knob(knob);
    // Both encoder pins read 1 at rest.
    int cw[] = {1, 0, 2, 3}, ccw[] = {2, 0, 1, 3};
    pins[0] = pins[1] = pins[2] = 1;
    shut_down = 1;
    dwin_shutdown();

    for (int i = 0; i < 4; i++) enc(cw[i]);
    check("one detent clockwise", dwin->knob_steps, 4);
    for (int n = 0; n < 2; n++) for (int i = 0; i < 4; i++) enc(ccw[i]);
    check("then two counter-clockwise", dwin->knob_steps, -4);
    enc(1); enc(3); enc(1); enc(3);
    check("after bounces on one pin", dwin->knob_steps, -4);
    enc(0);
    check("after a jump of both pins", dwin->knob_steps, -4);
    enc(3);
    click_for(0, 3000); click_for(1, 20000);
    check("clicks: 3 ms glitch", dwin->knob_clicks, 0);
    click_for(0, 11000); click_for(0, 500000);
    check("clicks: held", dwin->knob_clicks, 1);
    click_for(1, 11000); click_for(0, 2000); click_for(1, 2000);
    click_for(0, 11000); click_for(1, 11000);
    check("clicks: second press with bounce", dwin->knob_clicks, 2);
    pins[2] = 0;
    dwin_shutdown();
    click_for(0, 50000);
    check("clicks: held at the shutdown", dwin->knob_clicks, 2);

    // The handshake's reply, a byte at a time, with the reader running between
    // the bytes: it must still go as one message, once the line is idle.
    static const uint8_t reply[] = {0xAA, 0, 'O', 'K', 0xCC, 0x33, 0xC3, 0x3C};
    for (size_t i = 0; i < sizeof(reply); i++)
        uart_irq(USART_SR_RXNE, reply[i]);
    check("messages before the line is idle", messages, 0);
    uart_irq(USART_SR_IDLE, 0);
    check("messages for the screen's reply", messages, 1);
    check("bytes of the screen's reply", received, sizeof(reply));
    return failures != 0;
}
C
} > "$OUT/knob.c"
gcc -Wall -Wextra -Wno-unused-parameter -Wno-pointer-to-int-cast \
    -o "$OUT/knob" "$OUT/knob.c"
"$OUT/knob"
