#pragma once

#include <stdint.h>

struct PostureSnapshot {
    const char* state;
    const char* result;
    const char* message;
    const char* ledName;
    const char* ledColor;
    uint8_t red;
    uint8_t green;
    uint8_t blue;
};

enum class OperationalState : uint8_t {
    Initializing,
    Waiting,
    NoPerson,
    TooClose,
    TooFar,
    WrongOrientation,
    PoorQuality,
    Capturing,
    Processing,
    Completed,
    Error
};

enum class PostureResult : uint8_t {
    Acceptable,
    MildDeviation,
    MarkedDeviation,
    Uncertain
};

PostureSnapshot getPostureSnapshot();
void setOperationalState(OperationalState state);
void setPostureResult(PostureResult result);
bool parseOperationalState(const char* value, OperationalState& state);
bool parsePostureResult(const char* value, PostureResult& result);
