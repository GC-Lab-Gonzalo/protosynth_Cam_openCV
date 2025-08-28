#include <WiFi.h>
#include <ArduinoJson.h>

// Definición de pines según Proto-Synth
// Potenciómetros (todos invertidos según especificación)
#define POT1_PIN 13  // Volumen maestro
#define POT2_PIN 14  // Vibrato LFO
#define POT3_PIN 12  // Saturación
#define POT4_PIN 27  // Velocidad glide

// Botones (pull-up)
#define BTN1_PIN 18  // Cambiar forma de onda
#define BTN2_PIN 4   // Grabación (mantener presionado)
#define BTN3_PIN 15  // Loop play/stop
#define BTN4_PIN 19  // Modo danza

// LEDs
#define LED1_PIN 23  // Indicador nota/tono
#define LED2_PIN 32  // Parpadeo vibrato
#define LED3_PIN 5   // Intensidad filtro
#define LED4_PIN 2   // Estado modo

// Sensor de luz para modo danza
#define LDR_PIN 26

// Variables para almacenar estados
int pot1_value = 0, pot2_value = 0, pot3_value = 0, pot4_value = 0;
int ldr_value = 0;
bool btn1_state = false, btn2_state = false, btn3_state = false, btn4_state = false;
bool btn1_last = false, btn2_last = false, btn3_last = false, btn4_last = false;

// Variables para debounce de botones
unsigned long btn1_lastTime = 0, btn2_lastTime = 0, btn3_lastTime = 0, btn4_lastTime = 0;
const unsigned long debounceDelay = 50;

// Variables para LEDs
int led1_brightness = 0, led2_brightness = 0, led3_brightness = 0, led4_brightness = 0;

// Variables para comunicación serial
unsigned long lastSendTime = 0;
const unsigned long sendInterval = 50; // Enviar cada 50ms

// Variables para suavizado de potenciómetros
const int numReadings = 5;
int pot1_readings[numReadings], pot2_readings[numReadings], pot3_readings[numReadings], pot4_readings[numReadings];
int pot1_readIndex = 0, pot2_readIndex = 0, pot3_readIndex = 0, pot4_readIndex = 0;
int pot1_total = 0, pot2_total = 0, pot3_total = 0, pot4_total = 0;
int pot1_average = 0, pot2_average = 0, pot3_average = 0, pot4_average = 0;

void setup() {
  Serial.begin(115200);
  Serial.println("ESP32 Proto-Synth iniciando...");
  
  // Configurar pines de entrada analógica
  pinMode(POT1_PIN, INPUT);
  pinMode(POT2_PIN, INPUT);
  pinMode(POT3_PIN, INPUT);
  pinMode(POT4_PIN, INPUT);
  pinMode(LDR_PIN, INPUT);
  
  // Configurar botones con pull-up interno
  pinMode(BTN1_PIN, INPUT_PULLUP);
  pinMode(BTN2_PIN, INPUT_PULLUP);
  pinMode(BTN3_PIN, INPUT_PULLUP);
  pinMode(BTN4_PIN, INPUT_PULLUP);
  
  // Configurar LEDs como salida
  pinMode(LED1_PIN, OUTPUT);
  pinMode(LED2_PIN, OUTPUT);
  pinMode(LED3_PIN, OUTPUT);
  pinMode(LED4_PIN, OUTPUT);
  
  // Inicializar arrays de suavizado
  for (int i = 0; i < numReadings; i++) {
    pot1_readings[i] = 0;
    pot2_readings[i] = 0;
    pot3_readings[i] = 0;
    pot4_readings[i] = 0;
  }
  
  // Test de LEDs al inicio
  Serial.println("Probando LEDs...");
  for (int i = 0; i < 3; i++) {
    digitalWrite(LED1_PIN, HIGH);
    digitalWrite(LED2_PIN, HIGH);
    digitalWrite(LED3_PIN, HIGH);
    digitalWrite(LED4_PIN, HIGH);
    delay(200);
    digitalWrite(LED1_PIN, LOW);
    digitalWrite(LED2_PIN, LOW);
    digitalWrite(LED3_PIN, LOW);
    digitalWrite(LED4_PIN, LOW);
    delay(200);
  }
  
  Serial.println("Proto-Synth listo!");
  Serial.println("Controles:");
  Serial.println("- Pot1 (Pin 13): Volumen maestro");
  Serial.println("- Pot2 (Pin 14): Vibrato LFO");
  Serial.println("- Pot3 (Pin 12): Saturación");  
  Serial.println("- Pot4 (Pin 27): Velocidad glide");
  Serial.println("- Btn1 (Pin 18): Cambiar forma de onda");
  Serial.println("- Btn2 (Pin 4): MANTENER 1.5s = Grabar");
  Serial.println("- Btn3 (Pin 15): Activar/desactivar música MP3");
  Serial.println("- Btn4 (Pin 19): Modo danza");
  Serial.println("- LDR (Pin 26): Sensor para modo danza");
}

void loop() {
  // Leer potenciómetros con suavizado
  readPotentiometers();
  
  // Leer sensor de luz
  ldr_value = analogRead(LDR_PIN);
  
  // Leer botones con debounce
  readButtons();
  
  // Procesar comandos del PC
  processSerialInput();
  
  // Enviar datos al PC
  if (millis() - lastSendTime >= sendInterval) {
    sendControlData();
    lastSendTime = millis();
  }
  
  // Actualizar LEDs
  updateLEDs();
  
  delay(10); // Pequeña pausa para estabilidad
}

void readPotentiometers() {
  // Potenciómetro 1 - Volumen maestro (invertido)
  pot1_total -= pot1_readings[pot1_readIndex];
  pot1_readings[pot1_readIndex] = analogRead(POT1_PIN);
  pot1_total += pot1_readings[pot1_readIndex];
  pot1_readIndex = (pot1_readIndex + 1) % numReadings;
  pot1_average = pot1_total / numReadings;
  pot1_value = pot1_average;
  
  // Potenciómetro 2 - Vibrato LFO (invertido)
  pot2_total -= pot2_readings[pot2_readIndex];
  pot2_readings[pot2_readIndex] = analogRead(POT2_PIN);
  pot2_total += pot2_readings[pot2_readIndex];
  pot2_readIndex = (pot2_readIndex + 1) % numReadings;
  pot2_average = pot2_total / numReadings;
  pot2_value = pot2_average;
  
  // Potenciómetro 3 - Saturación (invertido)
  pot3_total -= pot3_readings[pot3_readIndex];
  pot3_readings[pot3_readIndex] = analogRead(POT3_PIN);
  pot3_total += pot3_readings[pot3_readIndex];
  pot3_readIndex = (pot3_readIndex + 1) % numReadings;
  pot3_average = pot3_total / numReadings;
  pot3_value = pot3_average;
  
  // Potenciómetro 4 - Velocidad glide (invertido)
  pot4_total -= pot4_readings[pot4_readIndex];
  pot4_readings[pot4_readIndex] = analogRead(POT4_PIN);
  pot4_total += pot4_readings[pot4_readIndex];
  pot4_readIndex = (pot4_readIndex + 1) % numReadings;
  pot4_average = pot4_total / numReadings;
  pot4_value = pot4_average;
}

void readButtons() {
  unsigned long currentTime = millis();
  
  // Botón 1 - Cambiar forma de onda
  bool btn1_current = !digitalRead(BTN1_PIN); // Invertir porque es pull-up
  if (btn1_current != btn1_last && (currentTime - btn1_lastTime) > debounceDelay) {
    if (btn1_current) {
      Serial.println("btn1=1");
      digitalWrite(LED1_PIN, HIGH);
      delay(100);
      digitalWrite(LED1_PIN, LOW);
    }
    btn1_lastTime = currentTime;
  }
  btn1_last = btn1_current;
  
  // Botón 2 - Grabación (CORREGIDO para enviar tanto presión como liberación)
  bool btn2_current = !digitalRead(BTN2_PIN);
  if (btn2_current != btn2_last && (currentTime - btn2_lastTime) > debounceDelay) {
    if (btn2_current) {
      // Botón presionado
      Serial.println("btn2=1");
      digitalWrite(LED2_PIN, HIGH);
    } else {
      // Botón liberado
      Serial.println("btn2=0");
      digitalWrite(LED2_PIN, LOW);
    }
    btn2_lastTime = currentTime;
  }
  btn2_last = btn2_current;
  
  // Botón 3 - Loop play/stop
  bool btn3_current = !digitalRead(BTN3_PIN);
  if (btn3_current != btn3_last && (currentTime - btn3_lastTime) > debounceDelay) {
    if (btn3_current) {
      Serial.println("btn3=1");
      digitalWrite(LED3_PIN, HIGH);
      delay(100);
      digitalWrite(LED3_PIN, LOW);
    }
    btn3_lastTime = currentTime;
  }
  btn3_last = btn3_current;
  
  // Botón 4 - Modo danza
  bool btn4_current = !digitalRead(BTN4_PIN);
  if (btn4_current != btn4_last && (currentTime - btn4_lastTime) > debounceDelay) {
    if (btn4_current) {
      Serial.println("btn4=1");
      digitalWrite(LED4_PIN, HIGH);
      delay(100);
      digitalWrite(LED4_PIN, LOW);
    }
    btn4_lastTime = currentTime;
  }
  btn4_last = btn4_current;
}

void sendControlData() {
  // Crear JSON con datos de controles
  DynamicJsonDocument doc(512);
  doc["type"] = "controls";
  doc["pot1"] = pot1_value;  // Volumen maestro
  doc["pot2"] = pot2_value;  // Vibrato LFO
  doc["pot3"] = pot3_value;  // Saturación
  doc["pot4"] = pot4_value;  // Velocidad glide
  doc["ldr"] = ldr_value;    // Sensor de luz
  
  String output;
  serializeJson(doc, output);
  Serial.println(output);
}

void processSerialInput() {
  if (Serial.available()) {
    String input = Serial.readStringUntil('\n');
    input.trim();
    
    // Intentar procesar como JSON
    DynamicJsonDocument doc(512);
    DeserializationError error = deserializeJson(doc, input);
    
    if (!error) {
      String type = doc["type"];
      
      if (type == "config") {
        // Configuración inicial del PC
        Serial.println("Configuración recibida del PC");
      }
      else if (type == "leds") {
        // Actualizar LEDs según datos del PC
        led1_brightness = doc["led1"];
        led2_brightness = doc["led2"];
        led3_brightness = doc["led3"];
        led4_brightness = doc["led4"];
      }
    }
    else {
      // Procesar comandos simples si no es JSON válido
      if (input.startsWith("test_leds")) {
        testLEDs();
      }
      else if (input.startsWith("status")) {
        printStatus();
      }
    }
  }
}

void updateLEDs() {
  // Actualizar LEDs con PWM según valores recibidos del PC
  analogWrite(LED1_PIN, led1_brightness);
  analogWrite(LED2_PIN, led2_brightness);
  analogWrite(LED3_PIN, led3_brightness);
  analogWrite(LED4_PIN, led4_brightness);
}

void testLEDs() {
  Serial.println("Probando LEDs...");
  
  // Test individual de cada LED
  for (int led = 0; led < 4; led++) {
    int pin = (led == 0) ? LED1_PIN : (led == 1) ? LED2_PIN : (led == 2) ? LED3_PIN : LED4_PIN;
    
    Serial.println("LED " + String(led + 1) + " encendido");
    digitalWrite(pin, HIGH);
    delay(500);
    digitalWrite(pin, LOW);
    delay(200);
  }
  
  // Test de fade en todos los LEDs
  Serial.println("Test de fade...");
  for (int brightness = 0; brightness <= 255; brightness += 5) {
    analogWrite(LED1_PIN, brightness);
    analogWrite(LED2_PIN, brightness);
    analogWrite(LED3_PIN, brightness);
    analogWrite(LED4_PIN, brightness);
    delay(30);
  }
  
  for (int brightness = 255; brightness >= 0; brightness -= 5) {
    analogWrite(LED1_PIN, brightness);
    analogWrite(LED2_PIN, brightness);
    analogWrite(LED3_PIN, brightness);
    analogWrite(LED4_PIN, brightness);
    delay(30);
  }
  
  Serial.println("Test completado");
}

void printStatus() {
  Serial.println("=== ESTADO PROTO-SYNTH ===");
  Serial.println("Potenciómetros:");
  Serial.println("  Pot1 (Volumen): " + String(pot1_value) + " (invertido: " + String(4095 - pot1_value) + ")");
  Serial.println("  Pot2 (Vibrato): " + String(pot2_value) + " (invertido: " + String(4095 - pot2_value) + ")");
  Serial.println("  Pot3 (Saturación): " + String(pot3_value) + " (invertido: " + String(4095 - pot3_value) + ")");
  Serial.println("  Pot4 (Glide): " + String(pot4_value) + " (invertido: " + String(4095 - pot4_value) + ")");
  Serial.println("Sensor LDR: " + String(ldr_value));
  Serial.println("LEDs:");
  Serial.println("  LED1: " + String(led1_brightness));
  Serial.println("  LED2: " + String(led2_brightness));
  Serial.println("  LED3: " + String(led3_brightness));
  Serial.println("  LED4: " + String(led4_brightness));
  Serial.println("========================");
}

// Función para mostrar información de pines al inicio
void showPinMapping() {
  Serial.println("=== MAPEO DE PINES PROTO-SYNTH ===");
  Serial.println("ENTRADAS ANALÓGICAS:");
  Serial.println("  Pin 13 -> Potenciómetro 1 (Volumen maestro - invertido)");
  Serial.println("  Pin 14 -> Potenciómetro 2 (Vibrato LFO - invertido)");
  Serial.println("  Pin 12 -> Potenciómetro 3 (Saturación - invertido)");
  Serial.println("  Pin 27 -> Potenciómetro 4 (Velocidad glide - invertido)");
  Serial.println("  Pin 26 -> Sensor LDR (luz para modo danza)");
  Serial.println("");
  Serial.println("BOTONES (PULL-UP):");
  Serial.println("  Pin 18 -> Botón 1 (Cambiar forma de onda)");
  Serial.println("  Pin 4  -> Botón 2 (MANTENER 1.5s = Grabar)");
  Serial.println("  Pin 15 -> Botón 3 (Música MP3)");
  Serial.println("  Pin 19 -> Botón 4 (Modo danza)");
  Serial.println("");
  Serial.println("LEDS (SALIDAS PWM):");
  Serial.println("  Pin 23 -> LED 1 (Indicador nota/tono)");
  Serial.println("  Pin 32 -> LED 2 (Parpadeo vibrato)");
  Serial.println("  Pin 5  -> LED 3 (Intensidad filtro)");
  Serial.println("  Pin 2  -> LED 4 (Estado modo danza/loop)");
  Serial.println("");
  Serial.println("COMUNICACIÓN:");
  Serial.println("  115200 baud, JSON para datos complejos");
  Serial.println("  Comandos: 'test_leds', 'status'");
  Serial.println("=================================");
}