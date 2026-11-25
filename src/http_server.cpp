#include "http_server.h"

#include "camera_manager.h"
#include "posture_state.h"
#include "web_ui.h"

#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include "esp_camera.h"
#include "esp_http_server.h"

namespace {
httpd_handle_t mainServer = nullptr;
httpd_handle_t streamServer = nullptr;

template <typename TDocument>
esp_err_t sendJson(httpd_req_t* request, TDocument& document) {
    char response[512];
    const size_t length = serializeJson(document, response, sizeof(response));
    if (length == 0 || length >= sizeof(response)) {
        httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "No se pudo serializar la respuesta.");
        return ESP_FAIL;
    }
    httpd_resp_set_type(request, "application/json");
    httpd_resp_set_hdr(request, "Cache-Control", "no-store");
    return httpd_resp_send(request, response, length);
}

esp_err_t sendError(httpd_req_t* request, const char* status, const char* message) {
    JsonDocument document;
    document["error"] = message;
    httpd_resp_set_status(request, status);
    return sendJson(request, document);
}

void addSnapshotFields(JsonDocument& document) {
    const PostureSnapshot snapshot = getPostureSnapshot();
    document["state"] = snapshot.state;
    if (snapshot.result) {
        document["result"] = snapshot.result;
    } else {
        document["result"] = nullptr;
    }
    document["message"] = snapshot.message;
    document["simulationEnabled"] =
#if defined(ENABLE_STATE_SIMULATION)
        true;
#else
        false;
#endif

    JsonObject led = document["led"].to<JsonObject>();
    led["name"] = snapshot.ledName;
    led["color"] = snapshot.ledColor;
    led["red"] = snapshot.red;
    led["green"] = snapshot.green;
    led["blue"] = snapshot.blue;
}

esp_err_t indexHandler(httpd_req_t* request) {
    httpd_resp_set_type(request, "text/html; charset=utf-8");
    httpd_resp_set_hdr(request, "Cache-Control", "no-store");
    return httpd_resp_send(request, INDEX_HTML, HTTPD_RESP_USE_STRLEN);
}

esp_err_t postureHandler(httpd_req_t* request) {
    JsonDocument document;
    addSnapshotFields(document);
    return sendJson(request, document);
}

esp_err_t statusHandler(httpd_req_t* request) {
    JsonDocument document;
    document["device"] = "ESP32-S3";
    document["camera"] = "OV5640";
    document["cameraReady"] = isCameraReady();
    document["resolution"] = "640x480";
    document["ip"] = WiFi.localIP().toString();
    addSnapshotFields(document);
    return sendJson(request, document);
}

esp_err_t captureHandler(httpd_req_t* request) {
    if (!isCameraReady()) {
        return sendError(request, "503 Service Unavailable", "La cámara no está disponible.");
    }

    camera_fb_t* frame = esp_camera_fb_get();
    if (!frame) {
        return sendError(request, "503 Service Unavailable", "No se pudo obtener una imagen.");
    }

    httpd_resp_set_type(request, "image/jpeg");
    httpd_resp_set_hdr(request, "Cache-Control", "no-store");
    const esp_err_t result = httpd_resp_send(request,
                                              reinterpret_cast<const char*>(frame->buf),
                                              frame->len);
    esp_camera_fb_return(frame);
    return result;
}

esp_err_t streamHandler(httpd_req_t* request) {
    if (!isCameraReady()) {
        httpd_resp_set_status(request, "503 Service Unavailable");
        httpd_resp_send(request, "La cámara no está disponible.", HTTPD_RESP_USE_STRLEN);
        return ESP_FAIL;
    }

    httpd_resp_set_type(request, "multipart/x-mixed-replace;boundary=frame");

    bool firstFrame = true;
    while (true) {
        camera_fb_t* frame = esp_camera_fb_get();
        if (!frame) {
            Serial.println("[HTTP][ERROR] No se pudo obtener un fotograma.");
            return ESP_FAIL;
        }

        char partHeader[96];
        const int headerLength = snprintf(partHeader, sizeof(partHeader),
                                          "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n",
                                          static_cast<unsigned int>(frame->len));
        const char* boundary = firstFrame ? "--frame\r\n" : "\r\n--frame\r\n";
        esp_err_t result = headerLength > 0 && static_cast<size_t>(headerLength) < sizeof(partHeader)
            ? httpd_resp_send_chunk(request, boundary, strlen(boundary))
            : ESP_FAIL;
        firstFrame = false;
        if (result == ESP_OK) {
            result = httpd_resp_send_chunk(request, partHeader, headerLength);
        }
        if (result == ESP_OK) {
            result = httpd_resp_send_chunk(request,
                                           reinterpret_cast<const char*>(frame->buf),
                                           frame->len);
        }
        esp_camera_fb_return(frame);

        if (result != ESP_OK) {
            return result;
        }
    }
}

#if defined(ENABLE_STATE_SIMULATION)
esp_err_t simulatePostureHandler(httpd_req_t* request) {
    constexpr size_t MAX_BODY_SIZE = 128;
    if (request->content_len == 0) {
        return sendError(request, "400 Bad Request", "El cuerpo JSON no puede estar vacío.");
    }
    if (request->content_len > MAX_BODY_SIZE) {
        return sendError(request, "413 Payload Too Large", "El cuerpo JSON es demasiado grande.");
    }

    char body[MAX_BODY_SIZE + 1];
    size_t received = 0;
    while (received < request->content_len) {
        const int count = httpd_req_recv(request, body + received, request->content_len - received);
        if (count <= 0) {
            return sendError(request, "400 Bad Request", "No se pudo leer el cuerpo JSON.");
        }
        received += static_cast<size_t>(count);
    }
    body[received] = '\0';

    JsonDocument input;
    const DeserializationError parseError = deserializeJson(input, body, received);
    if (parseError) {
        return sendError(request, "400 Bad Request", "El cuerpo debe ser JSON válido.");
    }

    const bool hasState = input["state"].is<const char*>();
    const bool hasResult = input["result"].is<const char*>();
    if (hasState == hasResult) {
        return sendError(request, "400 Bad Request", "Indica exactamente un campo: state o result.");
    }

    if (hasState) {
        OperationalState state;
        if (!parseOperationalState(input["state"].as<const char*>(), state)) {
            return sendError(request, "400 Bad Request", "El estado operativo no es válido.");
        }
        setOperationalState(state);
    } else {
        PostureResult result;
        if (!parsePostureResult(input["result"].as<const char*>(), result)) {
            return sendError(request, "400 Bad Request", "El resultado postural no es válido.");
        }
        setPostureResult(result);
    }

    JsonDocument response;
    addSnapshotFields(response);
    return sendJson(request, response);
}
#endif

bool registerUri(httpd_handle_t server, const char* path, httpd_method_t method,
                 esp_err_t (*handler)(httpd_req_t*)) {
    httpd_uri_t uri{};
    uri.uri = path;
    uri.method = method;
    uri.handler = handler;
    return httpd_register_uri_handler(server, &uri) == ESP_OK;
}

void stopServers() {
    if (streamServer) {
        httpd_stop(streamServer);
        streamServer = nullptr;
    }
    if (mainServer) {
        httpd_stop(mainServer);
        mainServer = nullptr;
    }
}
}

bool startHttpServers() {
    httpd_config_t mainConfig = HTTPD_DEFAULT_CONFIG();
    mainConfig.server_port = 80;
    mainConfig.lru_purge_enable = true;

    if (httpd_start(&mainServer, &mainConfig) != ESP_OK) {
        Serial.println("[HTTP][ERROR] No se pudo iniciar el servidor principal.");
        return false;
    }

    bool registered =
        registerUri(mainServer, "/", HTTP_GET, indexHandler) &&
        registerUri(mainServer, "/posture", HTTP_GET, postureHandler) &&
        registerUri(mainServer, "/status", HTTP_GET, statusHandler) &&
        registerUri(mainServer, "/capture", HTTP_GET, captureHandler);
#if defined(ENABLE_STATE_SIMULATION)
    registered = registered &&
        registerUri(mainServer, "/posture", HTTP_POST, simulatePostureHandler);
#endif
    if (!registered) {
        Serial.println("[HTTP][ERROR] No se pudieron registrar las rutas principales.");
        stopServers();
        return false;
    }

    httpd_config_t streamConfig = HTTPD_DEFAULT_CONFIG();
    streamConfig.server_port = 81;
    streamConfig.ctrl_port = mainConfig.ctrl_port + 1;
    streamConfig.max_open_sockets = 4;
    streamConfig.lru_purge_enable = true;
    if (httpd_start(&streamServer, &streamConfig) != ESP_OK ||
        !registerUri(streamServer, "/stream", HTTP_GET, streamHandler)) {
        Serial.println("[HTTP][ERROR] No se pudo iniciar el servidor de video.");
        stopServers();
        return false;
    }

    Serial.println("[HTTP][INFO] Servidor principal en puerto 80; video en puerto 81.");
    Serial.println("[HTTP][INFO] Rutas: /, /posture, /status, /capture y /stream.");
#if defined(ENABLE_STATE_SIMULATION)
    Serial.println("[HTTP][WARN] Simulación de estados habilitada por compilación.");
#endif
    return true;
}
