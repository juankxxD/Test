#include "wifi_manager.h"

#include "secrets.h"

#include <Arduino.h>
#include <ESPmDNS.h>
#include <WiFi.h>

namespace {
constexpr uint32_t INITIAL_RETRY_MS = 1000;
constexpr uint32_t MAX_RETRY_MS = 60000;

uint32_t retryDelayMs = INITIAL_RETRY_MS;
uint32_t lastAttemptMs = 0;
bool wasConnected = false;
bool mdnsStarted = false;
bool credentialsAvailable = true;

bool deadlineReached(uint32_t now, uint32_t deadline) {
    return static_cast<int32_t>(now - deadline) >= 0;
}

void startConnectionAttempt(uint32_t now) {
    Serial.println("[WIFI][INFO] Intentando conectar.");
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    lastAttemptMs = now;
    retryDelayMs = retryDelayMs >= MAX_RETRY_MS / 2
        ? MAX_RETRY_MS
        : retryDelayMs * 2;
}

void startMdns() {
    if (MDNS.begin("posture-ai")) {
        MDNS.addService("http", "tcp", 80);
        mdnsStarted = true;
        Serial.println("[WIFI][INFO] mDNS disponible en posture-ai.local (HTTP en puerto 80).");
    } else {
        Serial.println("[WIFI][WARN] No se pudo iniciar mDNS.");
    }
}
}

void beginWifiManager() {
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);

    if (WIFI_SSID[0] == '\0' || WIFI_PASSWORD[0] == '\0') {
        credentialsAvailable = false;
        Serial.println("[WIFI][ERROR] Configura las credenciales en include/secrets.h.");
        return;
    }

    Serial.println("[WIFI][INFO] Iniciando conexión no bloqueante.");
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    lastAttemptMs = millis();
}

void updateWifiManager() {
    if (!credentialsAvailable) {
        return;
    }

    const uint32_t now = millis();
    const bool connected = WiFi.status() == WL_CONNECTED;

    if (connected) {
        if (!wasConnected) {
            wasConnected = true;
            retryDelayMs = INITIAL_RETRY_MS;
            Serial.printf("[WIFI][INFO] Conectado; IP: %s; RSSI: %d dBm\n",
                          WiFi.localIP().toString().c_str(), WiFi.RSSI());
            startMdns();
        }
        return;
    }

    if (wasConnected) {
        wasConnected = false;
        if (mdnsStarted) {
            MDNS.end();
            mdnsStarted = false;
        }
        Serial.println("[WIFI][WARN] Conexión perdida.");
    }

    if (deadlineReached(now, lastAttemptMs + retryDelayMs)) {
        startConnectionAttempt(now);
    }
}
