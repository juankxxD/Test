#include "led.h"

#include <Arduino.h>

namespace {
constexpr uint8_t LED_PIN = 48;
}

void ledInit() {
    pinMode(LED_PIN, OUTPUT);
    ledSet(0, 0, 0);
}

void ledSet(uint8_t red, uint8_t green, uint8_t blue) {
    neopixelWrite(LED_PIN, red, green, blue);
}
