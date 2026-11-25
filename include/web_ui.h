#pragma once

#include <Arduino.h>

static const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="es">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">

    <title>POSTURE AI</title>

    <style>

        * {
            box-sizing: border-box;
        }

        body {
            margin: 0;
            padding: 25px;
            font-family: Arial, sans-serif;
            background: #0b1020;
            color: white;
        }

        .container {
            max-width: 1100px;
            margin: auto;
        }

        header {
            text-align: center;
            margin-bottom: 30px;
        }

        header h1 {
            font-size: 32px;
            letter-spacing: 3px;
            margin-bottom: 8px;
        }

        header p {
            color: #94a3b8;
        }

        .layout {
            display: grid;
            grid-template-columns: 2fr 1fr;
            gap: 20px;
        }

        .card {
            background: #151e32;
            border: 1px solid #26334d;
            border-radius: 16px;
            padding: 20px;
        }

        .card h2 {
            font-size: 17px;
            margin-top: 0;
        }

        .video {
            width: 100%;
            border-radius: 12px;
            background: black;
            display: block;
        }

        .status {
            padding: 18px;
            border-radius: 12px;
            margin-top: 15px;
            background: #202b40;
            border-left: 5px solid #64748b;
        }

        .status h3 {
            margin: 0 0 10px;
            font-size: 21px;
        }

        .status p {
            color: #cbd5e1;
            margin: 0;
            line-height: 1.5;
        }

        .indicator {
            display: inline-block;
            width: 9px;
            height: 9px;
            border-radius: 50%;
            background: #64748b;
            margin-right: 7px;
        }

        .indicator.online {
            background: #22c55e;
        }

        .info {
            color: #94a3b8;
            font-size: 13px;
            margin-top: 15px;
        }

        .test-buttons {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-top: 15px;
        }

        button {
            padding: 10px 12px;
            border: 0;
            border-radius: 8px;
            cursor: pointer;
            color: white;
            background: #334155;
        }

        button:hover {
            opacity: 0.8;
        }

        .green { background: #15803d; }
        .yellow { background: #a16207; }
        .red { background: #b91c1c; }
        .blue { background: #1d4ed8; }
        .purple { background: #7e22ce; }

        @media(max-width: 750px) {
            body {
                padding: 15px;
            }

            .layout {
                grid-template-columns: 1fr;
            }
        }

    </style>
</head>

<body>

<div class="container">

    <header>
        <h1>POSTURE AI</h1>
        <p>Sistema inteligente de monitoreo postural</p>
    </header>

    <div class="layout">

        <!-- VIDEO -->
        <section class="card">

            <h2>
                <span class="indicator online"></span>
                Cámara en vivo
            </h2>

            <img
                class="video"
                id="videoStream"
                alt="Transmisión de cámara"
            >

            <p class="info">
                ESP32-S3 + OV5640 | Transmisión MJPEG
            </p>

        </section>

        <!-- EVALUACION -->
        <section class="card">

            <h2>Evaluación postural</h2>

            <div id="statusBox" class="status">

                <h3 id="statusTitle">
                    Esperando evaluación
                </h3>

                <p id="statusMessage">
                    Preparando sistema de monitoreo...
                </p>

            </div>

            <p class="info">
                El estado se actualizará automáticamente.
            </p>

            <p class="info">
                LED RGB: <strong id="ledState">Esperando</strong>
            </p>

            <hr style="border-color:#26334d; margin:20px 0;">

            <h2>Prueba de indicadores</h2>

            <p class="info">
                Estos botones permiten comprobar la interfaz y
                el LED mientras integramos la inteligencia artificial.
            </p>

            <div class="test-buttons" id="testButtons" style="display:none;">

                <button class="green"
                    onclick="changeState('result', 'acceptable')">
                    Correcto
                </button>

                <button class="yellow"
                    onclick="changeState('result', 'mild_deviation')">
                    Ajustar
                </button>

                <button class="red"
                    onclick="changeState('result', 'marked_deviation')">
                    Incorrecto
                </button>

                <button class="blue"
                    onclick="changeState('state', 'too_close')">
                    Alejarse
                </button>

                <button
                    onclick="changeState('state', 'too_far')"
                    class="purple">
                    Acercarse
                </button>

                <button
                    onclick="changeState('state', 'no_person')">
                    Sin persona
                </button>

            </div>

        </section>

    </div>

    <p class="info" style="text-align:center; margin-top:25px;">
        POSTURE AI | Sistema de asistencia postural
    </p>

</div>

<script>

    // ==================================
    // INICIAR VIDEO
    // ==================================

    const video = document.getElementById("videoStream");

    video.src =
        "http://" + location.hostname + ":81/stream";


    // ==================================
    // ACTUALIZAR INTERFAZ
    // ==================================

    function renderPosture(data) {

        const box = document.getElementById("statusBox");

        const title = document.getElementById("statusTitle");

        const message = document.getElementById("statusMessage");

        const led = document.getElementById("ledState");

        const displayState = data.result || data.state;
        box.className = "status " + displayState;

        const titles = {

            acceptable: "Categoría aceptable",

            mild_deviation: "Categoría de desviación leve",

            marked_deviation: "Categoría de desviación marcada",

            too_close: "Demasiado cerca",

            too_far: "Demasiado lejos",

            wrong_orientation: "Orientación incorrecta",

            poor_quality: "Calidad insuficiente",

            capturing: "Capturando imagen",

            processing: "Procesando evaluación",

            completed: "Evaluación completada",

            error: "Error del sistema",

            no_person: "Persona no detectada",

            waiting: "Esperando evaluación",

            initializing: "Inicializando",

            uncertain: "Resultado incierto"

        };

        title.textContent =
            titles[displayState] || "Estado desconocido";

        message.textContent = data.message;

        box.style.borderLeftColor = data.led.color;
        led.textContent = data.led.name + " (" + data.led.color + ")";
        document.getElementById("testButtons").style.display =
            data.simulationEnabled ? "flex" : "none";
    }


    // ==================================
    // CONSULTAR ESTADO
    // ==================================

    async function getPosture() {

        try {

            const response = await fetch(
                "/posture?t=" + Date.now()
            );

            const data = await response.json();

            renderPosture(data);

        }
        catch(error) {

            console.log("Error consultando estado:", error);

        }

    }


    // ==================================
    // CAMBIAR ESTADO PARA PRUEBAS
    // ==================================

    async function changeState(type, value) {

        try {

            const response = await fetch(
                "/posture",
                {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ [type]: value })
                }
            );

            if (!response.ok) {
                throw new Error("HTTP " + response.status);
            }

            const data = await response.json();

            renderPosture(data);

        }
        catch(error) {

            console.log("Error cambiando estado:", error);

        }

    }


    // Actualizar cada segundo
    getPosture();

    setInterval(getPosture, 1000);

</script>

</body>
</html>
)rawliteral";
