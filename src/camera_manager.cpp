#include "camera_manager.h"

#include <Arduino.h>
#include "esp_camera.h"

namespace {
constexpr int8_t PWDN_GPIO_NUM = -1;
constexpr int8_t RESET_GPIO_NUM = -1;
constexpr int8_t XCLK_GPIO_NUM = 15;
constexpr int8_t SIOD_GPIO_NUM = 4;
constexpr int8_t SIOC_GPIO_NUM = 5;
constexpr int8_t Y2_GPIO_NUM = 11;
constexpr int8_t Y3_GPIO_NUM = 9;
constexpr int8_t Y4_GPIO_NUM = 8;
constexpr int8_t Y5_GPIO_NUM = 10;
constexpr int8_t Y6_GPIO_NUM = 12;
constexpr int8_t Y7_GPIO_NUM = 18;
constexpr int8_t Y8_GPIO_NUM = 17;
constexpr int8_t Y9_GPIO_NUM = 16;
constexpr int8_t VSYNC_GPIO_NUM = 6;
constexpr int8_t HREF_GPIO_NUM = 7;
constexpr int8_t PCLK_GPIO_NUM = 13;

bool cameraReady = false;
}

bool initializeCamera() {
    camera_config_t config{};
    config.ledc_channel = LEDC_CHANNEL_0;
    config.ledc_timer = LEDC_TIMER_0;
    config.pin_d0 = Y2_GPIO_NUM;
    config.pin_d1 = Y3_GPIO_NUM;
    config.pin_d2 = Y4_GPIO_NUM;
    config.pin_d3 = Y5_GPIO_NUM;
    config.pin_d4 = Y6_GPIO_NUM;
    config.pin_d5 = Y7_GPIO_NUM;
    config.pin_d6 = Y8_GPIO_NUM;
    config.pin_d7 = Y9_GPIO_NUM;
    config.pin_xclk = XCLK_GPIO_NUM;
    config.pin_pclk = PCLK_GPIO_NUM;
    config.pin_vsync = VSYNC_GPIO_NUM;
    config.pin_href = HREF_GPIO_NUM;
    config.pin_sccb_sda = SIOD_GPIO_NUM;
    config.pin_sccb_scl = SIOC_GPIO_NUM;
    config.pin_pwdn = PWDN_GPIO_NUM;
    config.pin_reset = RESET_GPIO_NUM;
    config.xclk_freq_hz = 20000000;
    config.pixel_format = PIXFORMAT_JPEG;
    config.frame_size = FRAMESIZE_VGA;
    config.jpeg_quality = 12;
    config.fb_count = 2;
    config.grab_mode = CAMERA_GRAB_LATEST;
    config.fb_location = CAMERA_FB_IN_PSRAM;

    Serial.println("[CAM][INFO] Inicializando cámara.");
    const esp_err_t error = esp_camera_init(&config);
    if (error != ESP_OK) {
        Serial.printf("[CAM][ERROR] Falló la inicialización: 0x%x\n", error);
        return false;
    }

    sensor_t* sensor = esp_camera_sensor_get();
    if (sensor) {
        Serial.printf("[CAM][INFO] Sensor PID: 0x%04X\n", sensor->id.PID);
        if (sensor->id.PID != 0x5640) {
            Serial.println("[CAM][WARN] El sensor detectado no coincide con OV5640.");
        }
    } else {
        Serial.println("[CAM][WARN] No se pudo consultar el sensor de cámara.");
    }

    cameraReady = true;
    return true;
}

bool isCameraReady() {
    return cameraReady;
}
