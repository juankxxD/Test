#include "posture_state.h"

#include "led.h"

#include <Arduino.h>
#include <cstring>

namespace {
portMUX_TYPE stateMux = portMUX_INITIALIZER_UNLOCKED;
OperationalState currentState = OperationalState::Initializing;
bool hasResult = false;
PostureResult currentResult = PostureResult::Uncertain;

struct Presentation {
    const char* name;
    const char* message;
    const char* ledName;
    const char* ledColor;
    uint8_t red;
    uint8_t green;
    uint8_t blue;
};

constexpr Presentation operationalPresentations[] = {
    {"initializing", "Inicializando el sistema.", "Cian", "#004040", 0, 64, 64},
    {"waiting", "Esperando evaluación postural.", "Apagado", "#000000", 0, 0, 0},
    {"no_person", "No se detecta ninguna persona. Ubícate frente a la cámara.", "Apagado", "#000000", 0, 0, 0},
    {"too_close", "Estás demasiado cerca. Aléjate de la cámara.", "Azul", "#000080", 0, 0, 128},
    {"too_far", "Acércate un poco para facilitar la detección.", "Violeta", "#600080", 96, 0, 128},
    {"wrong_orientation", "Gira hasta quedar en la orientación indicada.", "Naranja", "#804000", 128, 64, 0},
    {"poor_quality", "La imagen no tiene calidad suficiente. Ajusta la iluminación y repite.", "Naranja", "#804000", 128, 64, 0},
    {"capturing", "Capturando imagen.", "Cian", "#004040", 0, 64, 64},
    {"processing", "Procesando la evaluación.", "Cian", "#004040", 0, 64, 64},
    {"completed", "Evaluación completada.", "Verde", "#008000", 0, 128, 0},
    {"error", "Ocurrió un error en el sistema.", "Rojo", "#800000", 128, 0, 0}
};

constexpr Presentation resultPresentations[] = {
    {"acceptable", "Categoría de prueba: acceptable.", "Verde", "#008000", 0, 128, 0},
    {"mild_deviation", "Categoría de prueba: mild_deviation.", "Amarillo", "#404000", 64, 64, 0},
    {"marked_deviation", "Categoría de prueba: marked_deviation.", "Rojo", "#800000", 128, 0, 0},
    {"uncertain", "Categoría de prueba: uncertain.", "Violeta", "#600080", 96, 0, 128}
};

const Presentation& presentationFor(OperationalState state) {
    return operationalPresentations[static_cast<uint8_t>(state)];
}

const Presentation& presentationFor(PostureResult result) {
    return resultPresentations[static_cast<uint8_t>(result)];
}

void applyLed(const Presentation& presentation) {
    ledSet(presentation.red, presentation.green, presentation.blue);
}
}

PostureSnapshot getPostureSnapshot() {
    OperationalState state;
    bool resultIsAvailable;
    PostureResult result;

    portENTER_CRITICAL(&stateMux);
    state = currentState;
    resultIsAvailable = hasResult;
    result = currentResult;
    portEXIT_CRITICAL(&stateMux);

    const Presentation& presentation = resultIsAvailable
        ? presentationFor(result)
        : presentationFor(state);

    return {
        presentationFor(state).name,
        resultIsAvailable ? presentation.name : nullptr,
        presentation.message,
        presentation.ledName,
        presentation.ledColor,
        presentation.red,
        presentation.green,
        presentation.blue
    };
}

void setOperationalState(OperationalState state) {
    portENTER_CRITICAL(&stateMux);
    currentState = state;
    hasResult = false;
    portEXIT_CRITICAL(&stateMux);

    applyLed(presentationFor(state));
}

void setPostureResult(PostureResult result) {
    portENTER_CRITICAL(&stateMux);
    currentState = OperationalState::Completed;
    currentResult = result;
    hasResult = true;
    portEXIT_CRITICAL(&stateMux);

    applyLed(presentationFor(result));
}

bool parseOperationalState(const char* value, OperationalState& state) {
    if (!value) {
        return false;
    }

    for (uint8_t index = 0; index < sizeof(operationalPresentations) / sizeof(operationalPresentations[0]); ++index) {
        if (strcmp(value, operationalPresentations[index].name) == 0) {
            state = static_cast<OperationalState>(index);
            return true;
        }
    }
    return false;
}

bool parsePostureResult(const char* value, PostureResult& result) {
    if (!value) {
        return false;
    }

    for (uint8_t index = 0; index < sizeof(resultPresentations) / sizeof(resultPresentations[0]); ++index) {
        if (strcmp(value, resultPresentations[index].name) == 0) {
            result = static_cast<PostureResult>(index);
            return true;
        }
    }
    return false;
}
