#include <Arduino.h>

#include "camera_manager.h"
#include "http_server.h"
#include "led.h"
#include "posture_state.h"
#include "wifi_manager.h"

void setup() {
    Serial.begin(115200);
    ledInit();
    setOperationalState(OperationalState::Initializing);

    Serial.println();
    Serial.println("[BOOT][INFO] POSTURE AI CAMERA");

    if (!initializeCamera()) {
        setOperationalState(OperationalState::Error);
    }

    beginWifiManager();
    if (!startHttpServers()) {
        setOperationalState(OperationalState::Error);
    } else if (isCameraReady()) {
        setOperationalState(OperationalState::Waiting);
    }
}

void loop() {
    updateWifiManager();
    yield();
}
