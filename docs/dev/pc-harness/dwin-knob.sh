#!/usr/bin/env bash
# The DWIN shutdown knob reader's decode and debounce, run on the PC: the table
# and the two functions are cut out of dwin_uart.c and compiled with stub pins
# and a stub clock. Run from anywhere; needs gcc.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)/firmware/kalico-dwin/src/stm32/dwin_uart.c"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT

{
    cat <<'C'
#include <stdint.h>
#include <stdio.h>
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(a[0]))
#define CLICK_DEBOUNCE_US 10000
static uint32_t now_us;
static uint8_t pins[3];
struct gpio_in { int n; };
static uint8_t gpio_in_read(struct gpio_in g) { return pins[g.n]; }
static uint32_t timer_read_time(void) { return now_us; }
static uint32_t timer_from_us(uint32_t us) { return us; }
struct dwin_uart {
    struct gpio_in knob_pins[3];
    uint8_t knob_invert, knob_last, click_raw, click_state, knob_clicks;
    uint32_t click_time;
    int16_t knob_steps;
};
C
    sed -n '/^static const int8_t knob_quadrature/,/^};/p' "$SRC"
    # knob_read and knob_sample: from the first up to note_activity.
    awk '/^knob_read\(/ {print "static uint_fast8_t"; on = 1}
         /^note_activity\(/ {on = 0}
         on' "$SRC" | sed '$d'
    cat <<'C'
// The Aquila: both encoder pins read 1 at rest; the click is inverted.
static struct dwin_uart d = { .knob_pins = {{0}, {1}, {2}}, .knob_invert = 4 };
static void start(void) {
    d.knob_last = knob_read(&d);
    d.click_raw = d.click_state = d.knob_last >> 2;
}
static void enc(int s) {
    pins[0] = s & 1; pins[1] = s >> 1;
    for (int i = 0; i < 3; i++) knob_sample(&d);
}
static void click_for(int level, int us) {
    pins[2] = level; knob_sample(&d); now_us += us; knob_sample(&d);
}
int main(void) {
    int cw[] = {1, 0, 2, 3}, ccw[] = {2, 0, 1, 3};
    pins[0] = pins[1] = pins[2] = 1;
    start();
    for (int i = 0; i < 4; i++) enc(cw[i]);
    printf("one detent clockwise: %d\n", d.knob_steps);
    for (int n = 0; n < 2; n++) for (int i = 0; i < 4; i++) enc(ccw[i]);
    printf("then two counter-clockwise: %d\n", d.knob_steps);
    enc(1); enc(3); enc(1); enc(3);
    printf("after bounces on one pin: %d\n", d.knob_steps);
    enc(0);
    printf("after a jump of both pins: %d\n", d.knob_steps);
    enc(3);
    click_for(0, 3000); click_for(1, 20000);
    printf("3 ms glitch: %u clicks\n", d.knob_clicks);
    click_for(0, 11000); click_for(0, 500000);
    printf("held: %u clicks\n", d.knob_clicks);
    click_for(1, 11000); click_for(0, 2000); click_for(1, 2000);
    click_for(0, 11000); click_for(1, 11000);
    printf("second press with bounce: %u clicks\n", d.knob_clicks);
    pins[2] = 0;
    start();
    click_for(0, 50000);
    printf("held at the shutdown: %u clicks\n", d.knob_clicks);
    return 0;
}
C
} > "$OUT/knob.c"
gcc -Wall -Wextra -o "$OUT/knob" "$OUT/knob.c"
"$OUT/knob"
