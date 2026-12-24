// Raw byte passthrough to a DWIN (Ender-3 V2 class) screen on USART3
//
// The host builds complete DWIN frames (AA <cmd> <args> CC 33 C3 3C) and
// sends them in pieces with dwin_write. This code only queues the bytes and
// clocks them out at the screen's baud, so a frame longer than one Klipper
// message is reassembled simply by arriving in order. Bytes from the screen
// (command replies) are forwarded with dwin_received, batched until the line
// goes idle or a message's worth is waiting: one message per byte would need
// more bandwidth than the host link has, and the MCU drops what doesn't fit.
//
// Flow control is by credit: dwin_query reports the free space in the
// transmit queue, and the host never sends more than that. A write that
// doesn't fit is dropped whole and flagged, so a frame is never cut short.
//
// Watchdog: the host gives the MCU a short frame sequence at startup. If no
// dwin_write or dwin_query arrives for timeout ticks, the MCU sends it once,
// so the screen shows that the host is gone instead of a stale status.
//
// Knob: a shutdown clears every timer, and buttons.c reads the knob from one.
// So that the screen can still restart the printer, dwin_knob_task reads it,
// only while shut down, and the host polls the counts with dwin_knob_query.
// While the MCU runs, buttons.c owns the knob. The reader wakes itself on every
// pass of the tasks, so it has a wake flag of its own: sharing dwin_task's
// would send each byte from the screen as a message of its own.
//
// This file may be distributed under the terms of the GNU GPLv3 license.

#include <string.h> // memcpy
#include "autoconf.h" // CONFIG_MACH_STM32F1
#include "basecmd.h" // oid_alloc
#include "board/armcm_boot.h" // armcm_enable_irq
#include "board/gpio.h" // gpio_in_setup
#include "board/irq.h" // irq_disable
#include "board/misc.h" // timer_read_time
#include "command.h" // DECL_COMMAND
#include "internal.h" // enable_pclock
#include "sched.h" // DECL_TASK

DECL_CONSTANT_STR("RESERVE_PINS_dwin", "PB11,PB10");
#define GPIO_Rx GPIO('B', 11)
#define GPIO_Tx GPIO('B', 10)

#define TX_SIZE 512 // power of two
#define RX_SIZE 32  // power of two
#define RX_BATCH 16 // bytes per dwin_received
#define FALLBACK_MAX 48
#define CHECK_TICKS (CONFIG_CLOCK_FREQ / 10)
// The click must hold this long to count
#define CLICK_DEBOUNCE_US 10000

#define CR1_FLAGS (USART_CR1_UE | USART_CR1_RE | USART_CR1_TE   \
                   | USART_CR1_RXNEIE | USART_CR1_IDLEIE)

struct dwin_uart {
    struct timer timer;
    uint32_t timeout_ticks, last_activity;
    uint8_t flags, fallback_len;
    uint8_t fallback[FALLBACK_MAX];
    // The shutdown knob reader. Pins in the order of the bits of knob_read():
    // encoder a, encoder b, click
    struct gpio_in knob_pins[3];
    uint8_t knob_invert, knob_last, click_raw, click_state, knob_clicks;
    uint32_t click_time;
    int16_t knob_steps;
};

enum {
    DF_ACTIVE = 1 << 0,     // a timeout is armed
    DF_TIMED_OUT = 1 << 1,  // timer saw the host go quiet
    DF_FALLBACK_SENT = 1 << 2,
    DF_OVERFLOW = 1 << 3,   // a write was dropped since the last query
    DF_KNOB = 1 << 4,       // the knob pins are configured
};

// Step for (previous << 2 | current) encoder pins, bit 0 pin a. A clockwise
// detent reads 3, 1, 0, 2, 3, as in klippy's buttons.py; a jump of both pins
// counts nothing.
static const int8_t knob_quadrature[16] = {
    0, -1, 1, 0,   1, 0, 0, -1,   -1, 0, 0, 1,   0, 1, -1, 0,
};

static uint8_t tx_buf[TX_SIZE], rx_buf[RX_SIZE];
// tx_head and rx_tail move only in task context, tx_tail and rx_head only in
// the IRQ handler.
static volatile uint16_t tx_head, tx_tail;
static volatile uint8_t rx_head, rx_tail;
static struct task_wake dwin_wake, dwin_knob_wake;
static struct dwin_uart *dwin; // the single instance, once configured
static uint8_t dwin_oid;

void
DWIN_USART_IRQHandler(void)
{
    uint32_t sr = USART3->SR;
    if (sr & (USART_SR_RXNE | USART_SR_ORE)) {
        // Reading DR after SR clears ORE as well
        uint8_t data = USART3->DR;
        uint8_t next = (rx_head + 1) & (RX_SIZE - 1);
        if (next != rx_tail) {
            rx_buf[rx_head] = data;
            rx_head = next;
        }
        if (((rx_head - rx_tail) & (RX_SIZE - 1)) >= RX_BATCH)
            sched_wake_task(&dwin_wake);
    } else if (sr & USART_SR_IDLE) {
        // Reading DR after SR clears IDLE
        (void)USART3->DR;
    }
    if (sr & USART_SR_IDLE)
        sched_wake_task(&dwin_wake);
    if (sr & USART_SR_TXE && USART3->CR1 & USART_CR1_TXEIE) {
        uint16_t tail = tx_tail;
        if (tail == tx_head) {
            USART3->CR1 = CR1_FLAGS;
        } else {
            USART3->DR = tx_buf[tail];
            tx_tail = (tail + 1) & (TX_SIZE - 1);
        }
    }
}

static uint_fast16_t
tx_free(void)
{
    return (TX_SIZE - 1) - ((tx_head - tx_tail) & (TX_SIZE - 1));
}

// Queue bytes to the screen. Task context only.
static int
tx_queue(const uint8_t *data, uint_fast16_t len)
{
    if (len > tx_free())
        return -1;
    uint_fast16_t head = tx_head;
    while (len--) {
        tx_buf[head] = *data++;
        head = (head + 1) & (TX_SIZE - 1);
    }
    tx_head = head;
    USART3->CR1 = CR1_FLAGS | USART_CR1_TXEIE;
    return 0;
}

static uint_fast8_t
knob_read(struct dwin_uart *d)
{
    uint_fast8_t i, status = 0;
    for (i = 0; i < ARRAY_SIZE(d->knob_pins); i++)
        status |= gpio_in_read(d->knob_pins[i]) << i;
    return status ^ d->knob_invert;
}

static void
knob_sample(struct dwin_uart *d)
{
    uint_fast8_t status = knob_read(d);
    d->knob_steps += knob_quadrature[(d->knob_last & 3) << 2 | (status & 3)];
    d->knob_last = status;

    // Only the click needs debouncing: an encoder's bounces cancel out
    uint_fast8_t click = status >> 2;
    uint32_t now = timer_read_time();
    if (click != d->click_raw) {
        d->click_raw = click;
        d->click_time = now;
    } else if (click != d->click_state
               && now - d->click_time >= timer_from_us(CLICK_DEBOUNCE_US)) {
        d->click_state = click;
        d->knob_clicks += click;
    }
}

static void
note_activity(struct dwin_uart *d)
{
    d->last_activity = timer_read_time();
    d->flags &= ~(DF_TIMED_OUT | DF_FALLBACK_SENT);
}

static uint_fast8_t
dwin_check_event(struct timer *t)
{
    struct dwin_uart *d = container_of(t, struct dwin_uart, timer);
    if (d->flags & DF_ACTIVE && !(d->flags & DF_FALLBACK_SENT)
        && !timer_is_before(t->waketime
                            , d->last_activity + d->timeout_ticks)) {
        d->flags |= DF_TIMED_OUT;
        sched_wake_task(&dwin_wake);
    }
    t->waketime += CHECK_TICKS;
    return SF_RESCHEDULE;
}

void
command_config_dwin(uint32_t *args)
{
    if (dwin)
        shutdown("Only one dwin screen is supported");
    struct dwin_uart *d = oid_alloc(args[0], command_config_dwin, sizeof(*d));
    uint32_t baud = args[1];
    if (!baud)
        shutdown("Invalid dwin baud");
    dwin = d;
    dwin_oid = args[0];

    enable_pclock((uint32_t)USART3);
    uint32_t pclk = get_pclock_frequency((uint32_t)USART3);
    uint32_t div = DIV_ROUND_CLOSEST(pclk, baud);
    USART3->BRR = (((div / 16) << USART_BRR_DIV_Mantissa_Pos)
                   | ((div % 16) << USART_BRR_DIV_Fraction_Pos));
    USART3->CR1 = CR1_FLAGS;
    armcm_enable_irq(DWIN_USART_IRQHandler, USART3_IRQn, 1);
    gpio_peripheral(GPIO_Rx, GPIO_FUNCTION(7), 1);
    gpio_peripheral(GPIO_Tx, GPIO_FUNCTION(7), 0);

    d->timer.func = dwin_check_event;
    d->timer.waketime = timer_read_time() + CHECK_TICKS;
    note_activity(d);
    sched_add_timer(&d->timer);
}
DECL_COMMAND(command_config_dwin, "config_dwin oid=%c baud=%u");

// Set the frame sequence sent on host loss, and arm the watchdog.
// timeout_ticks of 0 disarms it.
void
command_dwin_set_fallback(uint32_t *args)
{
    struct dwin_uart *d = oid_lookup(args[0], command_config_dwin);
    uint8_t len = args[2];
    if (len > FALLBACK_MAX)
        shutdown("dwin fallback too long");
    memcpy(d->fallback, command_decode_ptr(args[3]), len);
    d->fallback_len = len;
    d->timeout_ticks = args[1];
    if (d->timeout_ticks)
        d->flags |= DF_ACTIVE;
    else
        d->flags &= ~DF_ACTIVE;
    note_activity(d);
}
DECL_COMMAND(command_dwin_set_fallback,
             "dwin_set_fallback oid=%c timeout_ticks=%u data=%*s");

void
command_dwin_write(uint32_t *args)
{
    struct dwin_uart *d = oid_lookup(args[0], command_config_dwin);
    note_activity(d);
    if (tx_queue(command_decode_ptr(args[2]), args[1]))
        d->flags |= DF_OVERFLOW;
}
// Allowed in shutdown, so the host can still show why the printer stopped
DECL_COMMAND_FLAGS(command_dwin_write, HF_IN_SHUTDOWN,
                   "dwin_write oid=%c data=%*s");

void
command_dwin_query(uint32_t *args)
{
    struct dwin_uart *d = oid_lookup(args[0], command_config_dwin);
    note_activity(d);
    uint8_t overflow = !!(d->flags & DF_OVERFLOW);
    d->flags &= ~DF_OVERFLOW;
    sendf("dwin_state oid=%c free=%hu overflow=%c"
          , args[0], tx_free(), overflow);
}
DECL_COMMAND_FLAGS(command_dwin_query, HF_IN_SHUTDOWN, "dwin_query oid=%c");

// Pins for the shutdown knob reader. pull_up and invert have one bit per pin,
// in the order a, b, click
void
command_config_dwin_knob(uint32_t *args)
{
    struct dwin_uart *d = oid_lookup(args[0], command_config_dwin);
    uint8_t pull_up = args[4], i;
    for (i = 0; i < ARRAY_SIZE(d->knob_pins); i++)
        d->knob_pins[i] = gpio_in_setup(args[1 + i], (pull_up >> i) & 1);
    d->knob_invert = args[5];
    d->flags |= DF_KNOB;
}
DECL_COMMAND(command_config_dwin_knob,
             "config_dwin_knob oid=%c a_pin=%u b_pin=%u click_pin=%u"
             " pull_up=%c invert=%c");

// The counts run on from boot and wrap; the host takes the differences
void
command_dwin_knob_query(uint32_t *args)
{
    struct dwin_uart *d = oid_lookup(args[0], command_config_dwin);
    sendf("dwin_knob oid=%c steps=%hi clicks=%c"
          , args[0], d->knob_steps, d->knob_clicks);
}
DECL_COMMAND_FLAGS(command_dwin_knob_query, HF_IN_SHUTDOWN,
                   "dwin_knob_query oid=%c");

void
dwin_task(void)
{
    if (!sched_check_wake(&dwin_wake) || !dwin)
        return;
    struct dwin_uart *d = dwin;

    if (d->flags & DF_TIMED_OUT && !(d->flags & DF_FALLBACK_SENT)) {
        // Drop whatever is half sent and start the fallback on a clean frame
        irq_disable();
        tx_head = tx_tail;
        irq_enable();
        tx_queue(d->fallback, d->fallback_len);
        d->flags |= DF_FALLBACK_SENT;
    }

    uint8_t data[RX_BATCH], count = 0, tail = rx_tail;
    while (tail != rx_head && count < sizeof(data)) {
        data[count++] = rx_buf[tail];
        tail = (tail + 1) & (RX_SIZE - 1);
    }
    rx_tail = tail;
    if (count)
        sendf("dwin_received oid=%c data=%*s", dwin_oid, count, data);
    if (tail != rx_head)
        sched_wake_task(&dwin_wake);
}
DECL_TASK(dwin_task);

// Woken only by a shutdown and then by itself: no timers are left to pace the
// reads, so the knob is read on every pass of the tasks
void
dwin_knob_task(void)
{
    if (!sched_check_wake(&dwin_knob_wake) || !sched_is_shutdown())
        return;
    knob_sample(dwin);
    sched_wake_task(&dwin_knob_wake);
}
DECL_TASK(dwin_knob_task);

void
dwin_shutdown(void)
{
    // Timers are gone after a shutdown, so the watchdog stops; writes still
    // work. Keep any queued bytes so a frame in flight isn't cut.
    if (!dwin)
        return;
    dwin->flags &= ~(DF_ACTIVE | DF_TIMED_OUT);
    if (dwin->flags & DF_KNOB) {
        // Start from the pins as they are: a knob held down is not a click
        uint_fast8_t status = knob_read(dwin);
        dwin->knob_last = status;
        dwin->click_raw = dwin->click_state = status >> 2;
        sched_wake_task(&dwin_knob_wake);
    }
}
DECL_SHUTDOWN(dwin_shutdown);
