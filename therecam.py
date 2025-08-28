import cv2
import numpy as np
import pyaudio
import math
import threading
import time
import mediapipe as mp
import pygame
import os
import serial
import json
import serial.tools.list_ports
from datetime import datetime
import subprocess
import tempfile

class VideoRecorder:
    def __init__(self, sample_rate=44100):
        self.recording = False
        self.frames = []
        self.audio_data = []
        self.start_time = None
        self.duration = 15  # segundos
        self.sample_rate = sample_rate
        self.output_dir = "recordings"
        
        # Variables para sincronización
        self.expected_fps = 30
        self.frame_duration = 1.0 / self.expected_fps  # 0.0333... segundos por frame
        self.last_frame_time = None
        
        # Crear directorio si no existe
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)
            print(f"Directorio creado: {self.output_dir}")
    
    def start_recording(self, width, height, fps=30):
        """Inicia la grabación"""
        if self.recording:
            return False
            
        self.recording = True
        self.frames = []
        self.audio_data = []
        self.start_time = time.time()
        self.last_frame_time = self.start_time
        self.width = width
        self.height = height
        self.expected_fps = fps
        self.frame_duration = 1.0 / fps
        
        print(f"🔴 GRABACIÓN INICIADA - {self.duration} segundos a {fps} FPS")
        return True
    
    def add_frame(self, frame):
        """Añade un frame de video con control de timing"""
        if not self.recording:
            return
            
        current_time = time.time()
        
        # Verificar si es tiempo de capturar el siguiente frame
        # Esto evita capturar frames demasiado rápido
        if current_time - self.last_frame_time >= self.frame_duration:
            frame_copy = frame.copy()
            self.frames.append(frame_copy)
            self.last_frame_time = current_time
    
    def add_audio_chunk(self, audio_chunk):
        """Añade datos de audio"""
        if self.recording:
            # Convertir a int16 para compatibilidad con ffmpeg
            audio_int16 = (audio_chunk * 32767).astype(np.int16)
            self.audio_data.extend(audio_int16)
    
    def should_stop_recording(self):
        """Verifica si debe parar la grabación"""
        if not self.recording:
            return False
        
        return time.time() - self.start_time >= self.duration
    
    def stop_recording(self):
        """Detiene y guarda la grabación usando ffmpeg con sincronización mejorada"""
        if not self.recording:
            return None
        
        self.recording = False
        
        if len(self.frames) == 0:
            print("❌ No hay frames para guardar")
            return None
        
        # Calcular estadísticas para debug
        actual_duration = time.time() - self.start_time
        actual_fps = len(self.frames) / actual_duration
        audio_duration = len(self.audio_data) / self.sample_rate
        
        print(f"📊 Estadísticas de grabación:")
        print(f"   - Duración real: {actual_duration:.2f}s")
        print(f"   - Frames capturados: {len(self.frames)}")
        print(f"   - FPS real: {actual_fps:.2f}")
        print(f"   - FPS objetivo: {self.expected_fps}")
        print(f"   - Duración audio: {audio_duration:.2f}s")
        print(f"   - Audio samples: {len(self.audio_data)}")
        
        # Generar nombre de archivo único
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"theremin_recording_{timestamp}.mp4"
        output_path = os.path.join(self.output_dir, output_filename)
        
        try:
            print(f"💾 Creando video con audio integrado...")
            
            # Crear archivos temporales
            temp_video = tempfile.NamedTemporaryFile(suffix='.avi', delete=False)
            temp_audio = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            
            # Escribir video temporal con FPS corregido
            fourcc = cv2.VideoWriter_fourcc(*'XVID')
            
            # Usar el FPS real calculado en lugar del teórico
            corrected_fps = max(15, min(60, actual_fps))  # Limitar entre 15-60 FPS
            video_writer = cv2.VideoWriter(temp_video.name, fourcc, corrected_fps, (self.width, self.height))
            
            for frame in self.frames:
                video_writer.write(frame)
            
            video_writer.release()
            temp_video.close()
            
            # Escribir audio temporal con duración exacta
            import wave
            with wave.open(temp_audio.name, 'wb') as wav_file:
                wav_file.setnchannels(1)  # Mono
                wav_file.setsampwidth(2)  # 16-bit
                wav_file.setframerate(self.sample_rate)
                
                if len(self.audio_data) > 0:
                    # Ajustar duración del audio al video
                    expected_audio_samples = int(actual_duration * self.sample_rate)
                    current_audio_samples = len(self.audio_data)
                    
                    if current_audio_samples > expected_audio_samples:
                        # Truncar audio si es más largo
                        audio_to_write = self.audio_data[:expected_audio_samples]
                    else:
                        # Extender con silencio si es más corto
                        silence_needed = expected_audio_samples - current_audio_samples
                        silence = np.zeros(silence_needed, dtype=np.int16)
                        audio_to_write = self.audio_data + silence.tolist()
                    
                    wav_file.writeframes(np.array(audio_to_write).tobytes())
                else:
                    # Si no hay audio, crear silencio de la duración correcta
                    silence_samples = int(actual_duration * self.sample_rate)
                    silence = np.zeros(silence_samples, dtype=np.int16)
                    wav_file.writeframes(silence.tobytes())
            
            temp_audio.close()
            
            # Combinar con ffmpeg usando parámetros mejorados para sincronización
            print("🎬 Combinando video y audio con ffmpeg...")
            
            ffmpeg_cmd = [
                'ffmpeg',
                '-y',  # Sobrescribir archivo de salida
                '-i', temp_video.name,  # Video de entrada
                '-i', temp_audio.name,  # Audio de entrada
                '-c:v', 'libx264',  # Codec de video H.264
                '-c:a', 'aac',  # Codec de audio AAC
                '-b:v', '2M',  # Bitrate de video
                '-b:a', '192k',  # Bitrate de audio
                '-r', str(self.expected_fps),  # Forzar FPS objetivo
                '-vsync', 'cfr',  # Constant frame rate
                '-async', '1',  # Sincronización de audio
                '-shortest',  # Terminar cuando el stream más corto termine
                '-avoid_negative_ts', 'make_zero',  # Evitar timestamps negativos
                output_path
            ]
            
            result = subprocess.run(ffmpeg_cmd, 
                                  capture_output=True, 
                                  text=True, 
                                  timeout=30)
            
            # Limpiar archivos temporales
            try:
                os.unlink(temp_video.name)
                os.unlink(temp_audio.name)
            except:
                pass
            
            if result.returncode == 0:
                print(f"✅ Video completo guardado: {output_path}")
                print(f"📈 Duración final: {self.duration}s @ {self.expected_fps} FPS")
                return output_path
            else:
                print(f"❌ Error con ffmpeg: {result.stderr}")
                
                # Fallback: guardar solo video si ffmpeg falla
                fallback_path = output_path.replace('.mp4', '_video_only.avi')
                fourcc = cv2.VideoWriter_fourcc(*'XVID')
                video_writer = cv2.VideoWriter(fallback_path, fourcc, corrected_fps, (self.width, self.height))
                
                for frame in self.frames:
                    video_writer.write(frame)
                
                video_writer.release()
                print(f"⚠️  Video sin audio guardado: {fallback_path}")
                return fallback_path
                
        except subprocess.TimeoutExpired:
            print("❌ Timeout procesando video")
            return None
        except FileNotFoundError:
            print("❌ ffmpeg no encontrado. Instala ffmpeg para combinar audio y video")
            print("   sudo apt install ffmpeg  (Linux)")
            print("   brew install ffmpeg  (macOS)")
            print("   Descarga desde https://ffmpeg.org/download.html  (Windows)")
            return None
        except Exception as e:
            print(f"❌ Error creando video: {e}")
            return None
    
    def get_remaining_time(self):
        """Obtiene tiempo restante de grabación"""
        if not self.recording:
            return 0
        
        elapsed = time.time() - self.start_time
        return max(0, self.duration - elapsed)

class HandThereminWithRecording:
    def __init__(self):
        print("Inicializando Theremin con grabación...")
        
        # Configuración de cámara
        self.camera_index = self.find_usb_camera()
        self.cap = cv2.VideoCapture(self.camera_index)
        
        if not self.cap.isOpened():
            print(f"Error: No se pudo abrir cámara {self.camera_index}")
            self.cap = cv2.VideoCapture(0)
            if not self.cap.isOpened():
                raise Exception("No se pudo abrir ninguna cámara")
        
        # Configuración de video
        self.fullscreen_width = 1920
        self.fullscreen_height = 1080
        
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        
        actual_width = self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)
        actual_height = self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        
        print(f"Resolución: {int(actual_width)}x{int(actual_height)}")
        
        self.width = self.fullscreen_width
        self.height = self.fullscreen_height
        self.center_x = self.fullscreen_width // 2
        self.center_y = self.fullscreen_height // 2
        
        # MediaPipe para manos
        self.mp_hands = mp.solutions.hands
        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=2,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        )
        
        # MediaPipe para pose corporal
        self.mp_pose = mp.solutions.pose
        self.pose = self.mp_pose.Pose(
            static_image_mode=False,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        )
        
        # Audio
        self.sample_rate = 44100
        self.chunk_size = 1024
        self.audio = pyaudio.PyAudio()
        self.stream = None
        
        # Grabador de video
        self.recorder = VideoRecorder(self.sample_rate)
        
        # Estado de detección
        self.running = True
        self.right_hand_detected = False
        self.left_hand_detected = False
        self.right_hand_x = 0
        self.right_hand_y = 0
        self.left_hand_x = 0
        self.left_hand_y = 0
        
        # Estado corporal para modo danza
        self.body_detected = False
        self.body_center_x = 0
        self.body_center_y = 0
        
        # Escala frigia
        self.base_scale = [
            164.8, 174.6, 196.0, 220.0, 246.9, 261.6, 293.7,
            329.6, 349.2, 392.0, 440.0, 493.9, 523.3, 587.3, 659.3
        ]
        
        # Parámetros de control
        self.filter_freq = 1000.0
        self.min_filter_freq = 200.0
        self.max_filter_freq = 3000.0
        self.max_distance = 500.0
        self.dead_zone = 30.0
        
        # Variables de audio
        self.frequency = self.base_scale[0]
        self.target_frequency = self.base_scale[0]
        self.glide_speed = 0.12
        self.volume = 0.7
        self.target_volume = 0.7
        self.volume_smooth = 0.95
        self.phase = 0.0
        self.sub_phase = 0.0
        
        # Filtro
        self.filter_x1 = 0.0
        self.filter_x2 = 0.0
        self.filter_y1 = 0.0
        self.filter_y2 = 0.0
        self.resonance = 1.2
        self.target_resonance = 1.2
        self.resonance_smooth = 0.95
        
        # Reverb
        self.reverb_delay_length = int(0.2 * self.sample_rate)
        self.reverb_buffer = np.zeros(self.reverb_delay_length)
        self.reverb_index = 0
        self.reverb_mix = 0.45
        self.reverb_feedback = 0.5
        
        # Formas de onda
        self.waveforms = ['sine', 'triangle', 'square', 'sawtooth']
        self.current_waveform = 0
        
        # Parámetros controlados por ESP32
        self.master_volume = 1.0
        self.vibrato_speed = 0.0
        self.vibrato_depth = 0.0
        self.vibrato_phase = 0.0
        self.sub_oscillator_mix = 0.0
        self.serial_glide_speed = 0.12
        
        # Estados de control
        self.background_music_enabled = False
        self.dance_mode = False
        
        # Variables para modo danza
        self.dance_sequence = []
        self.dance_sequence_index = 0
        self.last_sequence_time = 0
        self.sequence_interval = 0.5
        
        # Octava
        self.octave_multiplier = 1.0
        self.left_hand_closed_previous = False
        
        # Variables mejoradas para serial ESP32
        self.serial_port = None
        self.serial_connected = False
        self.serial_thread = None
        self.serial_reconnect_thread = None
        self.last_serial_activity = time.time()
        self.serial_timeout_threshold = 5.0  # segundos sin actividad antes de reconectar
        self.reconnect_interval = 3.0  # intervalo entre intentos de reconexión
        self.serial_lock = threading.Lock()  # Para thread safety
        
        # Pygame
        self.pygame_initialized = False
        self.background_music_file = None
        
        # Variables para efectos visuales
        self.right_hand_trail = []
        self.left_hand_trail = []
        self.body_trail = []
        self.max_trail_length = 10
        self.glow_phase = 0.0
        
        # Control de grabación simplificado
        self.last_btn2_press = 0
        self.btn2_hold_threshold = 1.5  # reducido a 1.5 segundos
        
        # Inicializar sistemas
        self.create_dance_sequence()
        self.init_audio()
        self.init_background_music()
        self.init_serial()
    
    def create_dance_sequence(self):
        """Crea secuencia de notas para modo danza"""
        sequence_pattern = [0, 2, 1, 4, 3, 6, 5, 7, 8, 6, 4, 2]
        self.dance_sequence = []
        
        for pattern_note in sequence_pattern:
            if pattern_note < len(self.base_scale):
                self.dance_sequence.append(self.base_scale[pattern_note])
        
        print(f"Secuencia de danza: {len(self.dance_sequence)} notas")
    
    def find_usb_camera(self):
        """Busca cámaras disponibles"""
        print("Buscando cámaras...")
        
        available_cameras = []
        
        for index in range(5):
            cap = cv2.VideoCapture(index)
            if cap.isOpened():
                ret, frame = cap.read()
                if ret:
                    width = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
                    height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
                    
                    camera_info = {
                        'index': index,
                        'width': int(width),
                        'height': int(height)
                    }
                    available_cameras.append(camera_info)
                    
                    print(f"Cámara {index}: {int(width)}x{int(height)}")
                
                cap.release()
        
        if not available_cameras:
            return 0
        
        # Priorizar cámaras USB (index > 0)
        usb_cameras = [cam for cam in available_cameras if cam['index'] > 0]
        
        if usb_cameras:
            return usb_cameras[0]['index']
        else:
            return available_cameras[0]['index']
    
    def find_esp32_port(self):
        """Busca puerto del ESP32 de manera más robusta"""
        try:
            ports = serial.tools.list_ports.comports()
            esp32_keywords = ['CP2102', 'CH340', 'UART', 'USB-SERIAL', 'ESP32', 'Silicon Labs']
            
            # Lista de puertos candidatos con prioridad
            candidates = []
            
            for port in ports:
                port_info = {
                    'device': port.device,
                    'description': port.description,
                    'priority': 0
                }
                
                # Asignar prioridad según palabras clave
                description_upper = port.description.upper()
                for i, keyword in enumerate(esp32_keywords):
                    if keyword.upper() in description_upper:
                        port_info['priority'] = len(esp32_keywords) - i
                        break
                
                # Prioridad extra para puertos que no sean el 0 (típicamente webcam)
                if 'COM' in port.device and port.device != 'COM1':
                    port_info['priority'] += 1
                elif '/dev/ttyUSB' in port.device or '/dev/ttyACM' in port.device:
                    port_info['priority'] += 1
                
                candidates.append(port_info)
            
            # Ordenar por prioridad (mayor primero)
            candidates.sort(key=lambda x: x['priority'], reverse=True)
            
            print("Puertos seriales encontrados:")
            for candidate in candidates:
                print(f"  {candidate['device']}: {candidate['description']} (prioridad: {candidate['priority']})")
            
            # Probar conexión con cada candidato
            for candidate in candidates:
                if candidate['priority'] > 0:  # Solo probar puertos con palabras clave
                    if self.test_serial_port(candidate['device']):
                        print(f"ESP32 verificado en: {candidate['device']}")
                        return candidate['device']
            
            return None
            
        except Exception as e:
            print(f"Error buscando puertos ESP32: {e}")
            return None

    def test_serial_port(self, port_device):
        """Prueba si un puerto es un ESP32 funcional"""
        try:
            test_port = serial.Serial(
                port=port_device,
                baudrate=115200,
                timeout=2.0,
                write_timeout=2.0
            )
            
            time.sleep(0.5)  # Dar tiempo al ESP32 para inicializar
            
            # Limpiar buffer de entrada
            test_port.flushInput()
            
            # Enviar comando de prueba
            test_command = '{"type":"ping"}\n'
            test_port.write(test_command.encode())
            
            # Esperar respuesta o datos del ESP32
            start_time = time.time()
            while time.time() - start_time < 2.0:
                if test_port.in_waiting > 0:
                    try:
                        response = test_port.readline().decode().strip()
                        if response:  # Si hay cualquier respuesta, es un buen signo
                            test_port.close()
                            return True
                    except:
                        pass
                time.sleep(0.1)
            
            test_port.close()
            return False
            
        except Exception as e:
            print(f"Error probando puerto {port_device}: {e}")
            return False

    def init_serial(self):
        """Inicializa comunicación serial con reconexión automática"""
        print("Inicializando conexión ESP32...")
        
        # Detener threads existentes
        if self.serial_reconnect_thread and self.serial_reconnect_thread.is_alive():
            return
        
        # Intentar conexión inicial
        self.connect_serial()
        
        # Iniciar thread de reconexión automática
        self.serial_reconnect_thread = threading.Thread(target=self.serial_reconnect_manager, daemon=True)
        self.serial_reconnect_thread.start()

    def connect_serial(self):
        """Establece conexión serial"""
        with self.serial_lock:
            try:
                # Cerrar conexión existente si la hay
                if self.serial_port and self.serial_port.is_open:
                    self.serial_port.close()
                    time.sleep(0.5)
                
                port = self.find_esp32_port()
                if not port:
                    print("ESP32 no encontrado")
                    self.serial_connected = False
                    return False
                
                self.serial_port = serial.Serial(
                    port=port,
                    baudrate=115200,
                    timeout=0.1,
                    write_timeout=1.0
                )
                
                time.sleep(2.0)  # Tiempo para que ESP32 se inicialice
                
                if self.serial_port.is_open:
                    self.serial_connected = True
                    self.last_serial_activity = time.time()
                    print(f"ESP32 conectado: {port}")
                    
                    # Iniciar thread de lectura si no existe
                    if not self.serial_thread or not self.serial_thread.is_alive():
                        self.serial_thread = threading.Thread(target=self.serial_reader, daemon=True)
                        self.serial_thread.start()
                    
                    return True
                
            except Exception as e:
                print(f"Error conectando ESP32: {e}")
                self.serial_connected = False
                return False
            
            return False

    def serial_reconnect_manager(self):
        """Maneja reconexiones automáticas del ESP32"""
        while self.running:
            try:
                if not self.serial_connected:
                    print("Intentando reconectar ESP32...")
                    if self.connect_serial():
                        print("ESP32 reconectado exitosamente")
                    else:
                        print(f"Reintentando conexión ESP32 en {self.reconnect_interval}s...")
                        time.sleep(self.reconnect_interval)
                        continue
                
                # Verificar si la conexión está activa
                if self.serial_connected and time.time() - self.last_serial_activity > self.serial_timeout_threshold:
                    print("Conexión ESP32 inactiva, reconectando...")
                    self.serial_connected = False
                    continue
                
                time.sleep(1.0)
                
            except Exception as e:
                print(f"Error en manager de reconexión: {e}")
                time.sleep(self.reconnect_interval)

    def serial_reader(self):
        """Thread mejorado para leer datos del ESP32"""
        consecutive_errors = 0
        max_consecutive_errors = 5
        
        while self.running and self.serial_connected:
            try:
                if not self.serial_port or not self.serial_port.is_open:
                    print("Puerto serial cerrado inesperadamente")
                    self.serial_connected = False
                    break
                
                if self.serial_port.in_waiting > 0:
                    line = self.serial_port.readline().decode('utf-8', errors='ignore').strip()
                    if line:
                        self.last_serial_activity = time.time()
                        self.process_serial_data(line)
                        consecutive_errors = 0  # Reset contador de errores
                
                time.sleep(0.01)
                
            except serial.SerialException as e:
                consecutive_errors += 1
                print(f"Error serial ({consecutive_errors}/{max_consecutive_errors}): {e}")
                
                if consecutive_errors >= max_consecutive_errors:
                    print("Demasiados errores seriales, marcando como desconectado")
                    self.serial_connected = False
                    break
                
                time.sleep(0.1)
                
            except Exception as e:
                consecutive_errors += 1
                print(f"Error inesperado en serial reader ({consecutive_errors}/{max_consecutive_errors}): {e}")
                
                if consecutive_errors >= max_consecutive_errors:
                    self.serial_connected = False
                    break
                
                time.sleep(0.1)
    
    def process_serial_data(self, data):
        """Procesa datos del ESP32"""
        try:
            # Intentar JSON
            try:
                json_data = json.loads(data)
                self.handle_json_command(json_data)
                return
            except json.JSONDecodeError:
                pass
            
            # Comando simple
            if '=' in data:
                key, value = data.split('=', 1)
                self.handle_serial_command(key.strip(), value.strip())
        
        except Exception as e:
            print(f"Error procesando serial: {e}")
    
    def handle_json_command(self, data):
        """Maneja comandos JSON del ESP32"""
        if data.get('type') == 'controls':
            if 'pot1' in data:
                self.master_volume = 2.0 - (float(data['pot1']) / 4095.0) * 1.9
            
            if 'pot2' in data:
                raw_val = 1.0 - (float(data['pot2']) / 4095.0)
                self.vibrato_speed = raw_val * 6.0
                self.vibrato_depth = raw_val * 0.03
            
            if 'pot3' in data:
                self.sub_oscillator_mix = 1.0 - (float(data['pot3']) / 4095.0)
            
            if 'pot4' in data:
                raw_val = 1.0 - (float(data['pot4']) / 4095.0)
                self.serial_glide_speed = 0.005 + raw_val * 0.8
                self.glide_speed = self.serial_glide_speed
            
            if 'ldr' in data and self.dance_mode:
                ldr_val = float(data['ldr']) / 4095.0
                self.filter_freq = self.min_filter_freq + ldr_val * (self.max_filter_freq - self.min_filter_freq)
    
    def handle_serial_command(self, key, value):
        """Maneja comandos individuales"""
        current_time = time.time()
        
        if key == 'btn1' and value == '1':
            self.current_waveform = (self.current_waveform + 1) % len(self.waveforms)
            print(f"Forma de onda: {self.waveforms[self.current_waveform]}")
        
        elif key == 'btn2':
            if value == '1':  # Botón presionado
                self.last_btn2_press = current_time
            elif value == '0':  # Botón liberado
                hold_duration = current_time - self.last_btn2_press
                
                if hold_duration >= self.btn2_hold_threshold:
                    # Mantener presionado inicia/para grabación
                    self.toggle_recording()
        
        elif key == 'btn3' and value == '1':
            self.toggle_background_music()
        
        elif key == 'btn4' and value == '1':
            self.dance_mode = not self.dance_mode
            if self.dance_mode:
                self.dance_sequence_index = 0
                self.last_sequence_time = time.time()
                print("MODO DANZA ACTIVADO")
            else:
                print("MODO DANZA DESACTIVADO")
    
    def toggle_recording(self):
        """Inicia o detiene grabación"""
        if self.recorder.recording:
            # Detener grabación
            result = self.recorder.stop_recording()
            if result:
                print(f"Grabación completada: {result}")
        else:
            # Iniciar grabación
            success = self.recorder.start_recording(self.width, self.height, 30)
            if success:
                print("¡GRABANDO! Mantén presionado botón 2 por 1.5 segundos para detener")
    
    def init_background_music(self):
        """Inicializa pygame para música de fondo"""
        try:
            pygame.mixer.pre_init(
                frequency=22050,
                size=-16,
                channels=2,
                buffer=1024
            )
            pygame.mixer.init()
            
            self.pygame_initialized = True
            print("Pygame inicializado")
            
            mp3_files = [f for f in os.listdir('.') if f.lower().endswith(('.mp3', '.wav', '.ogg'))]
            if mp3_files:
                self.background_music_file = mp3_files[0]
                print(f"Archivo de música: {self.background_music_file}")
            
        except Exception as e:
            print(f"Error pygame: {e}")
            self.pygame_initialized = False
    
    def toggle_background_music(self):
        """Activa/desactiva música de fondo"""
        if not self.pygame_initialized or not self.background_music_file:
            print("No hay música disponible")
            return
        
        try:
            if self.background_music_enabled:
                pygame.mixer.music.stop()
                self.background_music_enabled = False
                print("Música DESACTIVADA")
            else:
                pygame.mixer.music.load(self.background_music_file)
                pygame.mixer.music.set_volume(0.8)
                pygame.mixer.music.play(-1)
                self.background_music_enabled = True
                print(f"Música ACTIVADA: {self.background_music_file}")
        except Exception as e:
            print(f"Error música: {e}")
    
    def init_audio(self):
        """Inicializa audio"""
        try:
            self.stream = self.audio.open(
                format=pyaudio.paFloat32,
                channels=1,
                rate=self.sample_rate,
                output=True,
                frames_per_buffer=self.chunk_size * 2,
                stream_callback=self.audio_callback
            )
            print("Audio inicializado")
        
        except Exception as e:
            print(f"Error audio: {e}")
            self.stream = None
    
    def audio_callback(self, in_data, frame_count, time_info, status):
        """Callback de audio con grabación"""
        data = np.zeros(frame_count, dtype=np.float32)
        
        self.volume += (self.target_volume - self.volume) * (1.0 - self.volume_smooth)
        
        if self.volume > 0.01:
            self.resonance += (self.target_resonance - self.resonance) * (1.0 - self.resonance_smooth)
            
            freq_diff = self.target_frequency - self.frequency
            if abs(freq_diff) > 0.3:
                self.frequency += freq_diff * self.glide_speed
            else:
                self.frequency = self.target_frequency
            
            if self.vibrato_speed > 0:
                self.vibrato_phase += 2.0 * math.pi * self.vibrato_speed / self.sample_rate
                while self.vibrato_phase >= 2.0 * math.pi:
                    self.vibrato_phase -= 2.0 * math.pi
            
            # Coeficientes del filtro
            omega = 2.0 * math.pi * self.filter_freq / self.sample_rate
            sin_omega = math.sin(omega)
            cos_omega = math.cos(omega)
            alpha = sin_omega / (2.0 * max(0.5, self.resonance))
            
            b0 = (1.0 - cos_omega) / 2.0
            b1 = 1.0 - cos_omega
            b2 = (1.0 - cos_omega) / 2.0
            a0 = 1.0 + alpha
            a1 = -2.0 * cos_omega
            a2 = 1.0 - alpha
            
            b0 /= a0
            b1 /= a0
            b2 /= a0
            a1 /= a0
            a2 /= a0
            
            for i in range(frame_count):
                if self.vibrato_speed > 0:
                    vibrato_increment = 2.0 * math.pi * self.vibrato_speed / self.sample_rate
                    self.vibrato_phase += vibrato_increment
                    while self.vibrato_phase >= 2.0 * math.pi:
                        self.vibrato_phase -= 2.0 * math.pi
                
                freq_with_vibrato = self.frequency
                if self.vibrato_depth > 0 and self.vibrato_speed > 0:
                    lfo_value = math.sin(self.vibrato_phase)
                    freq_with_vibrato = self.frequency * (1.0 + lfo_value * self.vibrato_depth)
                
                phase_increment = 2.0 * math.pi * freq_with_vibrato / self.sample_rate
                self.phase += phase_increment
                
                while self.phase >= 2.0 * math.pi:
                    self.phase -= 2.0 * math.pi
                
                sub_freq = freq_with_vibrato * 0.5
                sub_phase_increment = 2.0 * math.pi * sub_freq / self.sample_rate
                self.sub_phase += sub_phase_increment
                
                while self.sub_phase >= 2.0 * math.pi:
                    self.sub_phase -= 2.0 * math.pi
                
                sample = self.generate_sample(self.phase)
                sub_sample = self.generate_sample(self.sub_phase)
                
                mixed_sample = sample * (1.0 - self.sub_oscillator_mix * 0.7) + sub_sample * (self.sub_oscillator_mix * 0.7)
                
                filtered_sample = (b0 * mixed_sample + 
                                 b1 * self.filter_x1 + 
                                 b2 * self.filter_x2 - 
                                 a1 * self.filter_y1 - 
                                 a2 * self.filter_y2)
                
                self.filter_x2 = self.filter_x1
                self.filter_x1 = mixed_sample
                self.filter_y2 = self.filter_y1
                self.filter_y1 = filtered_sample
                
                base_output = filtered_sample * self.volume * 0.4 * self.master_volume
                
                output = math.tanh(base_output * 0.8) * 0.75
                
                delayed_sample = self.reverb_buffer[self.reverb_index]
                reverb_input = output + (delayed_sample * self.reverb_feedback * 0.7)
                self.reverb_buffer[self.reverb_index] = reverb_input
                
                wet_signal = delayed_sample * self.reverb_mix * 0.8
                final_output = output + wet_signal
                
                final_output = math.tanh(final_output * 0.8) * 0.8
                final_output = max(-0.95, min(0.95, final_output))
                
                self.reverb_index = (self.reverb_index + 1) % self.reverb_delay_length
                
                data[i] = final_output
        
        # Grabar audio si está grabando
        if self.recorder.recording:
            self.recorder.add_audio_chunk(data)
        
        return (data.tobytes(), pyaudio.paContinue)
    
    def generate_sample(self, phase):
        """Genera muestra según forma de onda"""
        wave_type = self.waveforms[self.current_waveform]
        
        if wave_type == 'sine':
            return math.sin(phase)
        elif wave_type == 'triangle':
            t = (phase / (2 * math.pi)) % 1.0
            if t < 0.5:
                return 4 * t - 1
            else:
                return 3 - 4 * t
        elif wave_type == 'square':
            return 1.0 if math.sin(phase) >= 0 else -1.0
        elif wave_type == 'sawtooth':
            t = (phase / (2 * math.pi)) % 1.0
            return 2 * t - 1
        else:
            return math.sin(phase)
    
    def is_hand_closed(self, hand_landmarks):
        """Detecta si mano está cerrada"""
        thumb_tip = hand_landmarks.landmark[4]
        index_tip = hand_landmarks.landmark[8]
        
        distance = math.sqrt((thumb_tip.x - index_tip.x)**2 + (thumb_tip.y - index_tip.y)**2)
        return distance < 0.08
    
    def detect_hands(self, frame):
        """Detecta manos y controla parámetros"""
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = self.hands.process(rgb_frame)
        
        self.right_hand_detected = False
        self.left_hand_detected = False
        
        if results.multi_hand_landmarks and results.multi_handedness:
            for hand_landmarks, handedness in zip(results.multi_hand_landmarks, results.multi_handedness):
                hand_label = handedness.classification[0].label
                
                index_tip_landmark = hand_landmarks.landmark[8]
                hand_x = int(index_tip_landmark.x * self.width)
                hand_y = int(index_tip_landmark.y * self.height)
                
                distance = math.sqrt((hand_x - self.center_x)**2 + (hand_y - self.center_y)**2)
                distance_ratio = distance / self.max_distance
                
                if hand_label == "Right":
                    self.right_hand_detected = True
                    self.right_hand_x = hand_x
                    self.right_hand_y = hand_y
                    
                    # Mano derecha siempre controla tono
                    effective_distance = max(0, distance - self.dead_zone)
                    effective_max_distance = self.max_distance - self.dead_zone
                    
                    if effective_max_distance > 0:
                        distance_ratio = effective_distance / effective_max_distance
                        note_ratio = 1.0 - min(distance_ratio, 1.0)
                    else:
                        note_ratio = 1.0
                    
                    note_ratio = max(0.0, min(1.0, note_ratio))
                    note_index = int(note_ratio * (len(self.base_scale) - 1))
                    base_frequency = self.base_scale[note_index]
                    self.target_frequency = base_frequency * self.octave_multiplier
                
                elif hand_label == "Left":
                    self.left_hand_detected = True
                    self.left_hand_x = hand_x
                    self.left_hand_y = hand_y
                    
                    left_hand_closed = self.is_hand_closed(hand_landmarks)
                    
                    if left_hand_closed != self.left_hand_closed_previous:
                        if left_hand_closed:
                            self.octave_multiplier = 2.0
                        else:
                            self.octave_multiplier = 1.0
                        self.left_hand_closed_previous = left_hand_closed
                    
                    # Mano izquierda siempre controla filtro
                    filter_ratio = distance_ratio
                    filter_ratio = max(0.0, min(1.0, filter_ratio))
                    self.filter_freq = self.min_filter_freq + filter_ratio * (self.max_filter_freq - self.min_filter_freq)
        
        if not self.left_hand_detected and not self.right_hand_detected:
            self.target_volume *= 0.99
            if self.target_volume < 0.1:
                self.target_volume = 0.1
        else:
            self.target_volume = 0.8
    
    def detect_body_pose(self, frame):
        """Detecta pose corporal para modo danza - enfocado en caderas"""
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = self.pose.process(rgb_frame)
        
        self.body_detected = False
        
        if results.pose_landmarks:
            self.body_detected = True
            
            landmarks = results.pose_landmarks.landmark
            
            # Usar principalmente caderas para mejor detección de movimiento
            left_hip = landmarks[self.mp_pose.PoseLandmark.LEFT_HIP]
            right_hip = landmarks[self.mp_pose.PoseLandmark.RIGHT_HIP]
            
            # Centro de caderas como punto principal
            hip_center_x = (left_hip.x + right_hip.x) / 2.0
            hip_center_y = (left_hip.y + right_hip.y) / 2.0
            
            # Convertir a coordenadas de pantalla
            self.body_center_x = int(hip_center_x * self.width)
            self.body_center_y = int(hip_center_y * self.height)
            
            # Calcular distancia del centro de caderas para modular filtro
            distance = math.sqrt((self.body_center_x - self.center_x)**2 + (self.body_center_y - self.center_y)**2)
            distance_ratio = min(distance / self.max_distance, 1.0)
            
            self.filter_freq = self.min_filter_freq + distance_ratio * (self.max_filter_freq - self.min_filter_freq)
    
    def update_dance_sequence(self):
        """Actualiza secuencia de notas en modo danza"""
        current_time = time.time()
        
        if current_time - self.last_sequence_time >= self.sequence_interval:
            self.dance_sequence_index = (self.dance_sequence_index + 1) % len(self.dance_sequence)
            base_frequency = self.dance_sequence[self.dance_sequence_index]
            self.target_frequency = base_frequency * self.octave_multiplier
            self.last_sequence_time = current_time
    
    def update_trail(self, trail, x, y):
        """Actualiza estela de movimiento"""
        trail.append((x, y))
        if len(trail) > self.max_trail_length:
            trail.pop(0)
    
    def draw_recording_indicator(self, frame):
        """Dibuja indicador de grabación"""
        if not self.recorder.recording:
            return
        
        remaining_time = self.recorder.get_remaining_time()
        
        # Círculo rojo pulsante en la esquina superior derecha
        pulse = int(128 + 127 * math.sin(time.time() * 8))  # Pulso rápido
        record_color = (0, 0, pulse)  # Rojo pulsante
        
        # Posición del indicador
        indicator_x = self.width - 80
        indicator_y = 50
        
        # Círculo de grabación
        cv2.circle(frame, (indicator_x, indicator_y), 20, record_color, -1)
        cv2.circle(frame, (indicator_x, indicator_y), 20, (255, 255, 255), 2)
        
        # Texto "REC"
        cv2.putText(frame, "REC", (indicator_x - 20, indicator_y + 5), 
                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        
        # Tiempo restante
        time_text = f"{remaining_time:.1f}s"
        cv2.putText(frame, time_text, (indicator_x - 30, indicator_y + 40), 
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        
        # Barra de progreso
        progress_width = 100
        progress_height = 8
        progress_x = indicator_x - progress_width // 2
        progress_y = indicator_y + 60
        
        # Fondo de la barra
        cv2.rectangle(frame, (progress_x, progress_y), 
                     (progress_x + progress_width, progress_y + progress_height), 
                     (50, 50, 50), -1)
        
        # Progreso
        elapsed_ratio = 1.0 - (remaining_time / self.recorder.duration)
        progress_filled = int(progress_width * elapsed_ratio)
        
        if progress_filled > 0:
            cv2.rectangle(frame, (progress_x, progress_y), 
                         (progress_x + progress_filled, progress_y + progress_height), 
                         (0, 255, 0), -1)

    def draw_connection_status(self, frame):
        """Dibuja el estado de conexión de manera discreta"""
        status_y = 25
        
        if self.serial_connected:
            status_text = "Proto-Synth"
            status_color = (0, 80, 0)  # Verde muy tenue
        else:
            status_text = "Proto-Synth"
            status_color = (0, 0, 80)  # Rojo muy tenue
        
        cv2.putText(frame, status_text, (10, status_y), 
                   cv2.FONT_HERSHEY_SIMPLEX, 0.4, status_color, 1)
    
    def draw_interface(self, frame):
        """Dibuja interfaz visual con efectos tecnológicos sutiles y elementos transparentes"""
        
        # Crear overlay para elementos transparentes
        overlay = frame.copy()
        
        # Actualizar fase para efectos pulsantes
        self.glow_phase += 0.05
        
        # Círculos de referencia básicos
        center_size = int(6 * (self.width / 640))
        distance_circle_size = int(self.max_distance)
        dead_zone_circle_size = int(self.dead_zone)
        
        # Centro con pulso suave - AHORA BLANCO
        pulse_intensity = 0.8 + 0.2 * math.sin(self.glow_phase)
        center_color = tuple(int(200 * pulse_intensity) for _ in range(3))  # Blanco pulsante
        cv2.circle(frame, (self.center_x, self.center_y), center_size, center_color, -1)
        
        # Círculos de referencia
        cv2.circle(frame, (self.center_x, self.center_y), distance_circle_size, (40, 40, 40), 1)
        cv2.circle(frame, (self.center_x, self.center_y), dead_zone_circle_size, (60, 60, 150), 1)
        
        hand_circle_size = int(5 * (self.width / 640))
        line_thickness = max(1, int(2 * (self.width / 640)))
        
        # Dibujar según el modo
        if self.dance_mode:
            # Modo danza: mostrar cuerpo con efectos
            if self.body_detected:
                # Actualizar estela corporal con colores originales transparentes
                self.update_trail(self.body_trail, self.body_center_x, self.body_center_y)
                
                # Dibujar estela con colores originales en overlay (menos transparente y más grande)
                for i, (x, y) in enumerate(self.body_trail):
                    alpha = (i + 1) / len(self.body_trail)
                    trail_color = tuple(int(c * alpha) for c in (255, 100, 255))  # Magenta original
                    trail_size = max(2, int(alpha * 8))  # Más grande (era 4, ahora 8)
                    cv2.circle(overlay, (x, y), trail_size, trail_color, -1)
                
                # Punto principal con colores originales (no transparente)
                glow_intensity = 0.8 + 0.4 * math.sin(self.glow_phase * 2)
                outer_color = tuple(int(c * 0.3) for c in (255, 100, 255))
                cv2.circle(frame, (self.body_center_x, self.body_center_y), hand_circle_size + 8, outer_color, -1)
                cv2.circle(frame, (self.body_center_x, self.body_center_y), hand_circle_size, (255, 0, 255), -1)
                
                # Líneas con colores originales en overlay (transparente)
                cv2.line(overlay, (self.center_x, self.center_y), (self.body_center_x, self.body_center_y), 
                        (100, 0, 100), line_thickness + 2)
                cv2.line(overlay, (self.center_x, self.center_y), (self.body_center_x, self.body_center_y), 
                        (200, 50, 200), line_thickness)
        else:
            # Modo normal: mostrar manos con efectos
            if self.right_hand_detected:
                # Actualizar estela mano derecha con colores originales transparentes
                self.update_trail(self.right_hand_trail, self.right_hand_x, self.right_hand_y)
                
                # Color dinámico basado en frecuencia
                freq_ratio = (self.frequency - self.base_scale[0]) / (self.base_scale[-1] - self.base_scale[0])
                green_intensity = int(120 + 135 * freq_ratio)
                
                # Dibujar estela con colores verdes originales en overlay (menos transparente y más grande)
                for i, (x, y) in enumerate(self.right_hand_trail):
                    alpha = (i + 1) / len(self.right_hand_trail)
                    trail_color = (0, int(green_intensity * alpha), 0)  # Verde original
                    trail_size = max(2, int(alpha * 8))  # Más grande (era 4, ahora 8)
                    cv2.circle(overlay, (x, y), trail_size, trail_color, -1)
                
                # Punto principal con color original (no transparente)
                outer_color = (0, int(green_intensity * 0.3), 0)
                cv2.circle(frame, (self.right_hand_x, self.right_hand_y), hand_circle_size + 8, outer_color, -1)
                cv2.circle(frame, (self.right_hand_x, self.right_hand_y), hand_circle_size, (0, green_intensity, 0), -1)
                
                # Líneas con colores verdes originales en overlay (transparente)
                cv2.line(overlay, (self.center_x, self.center_y), (self.right_hand_x, self.right_hand_y), 
                        (0, int(green_intensity * 0.5), 0), line_thickness + 2)
                cv2.line(overlay, (self.center_x, self.center_y), (self.right_hand_x, self.right_hand_y), 
                        (0, green_intensity, 0), line_thickness)
            
            if self.left_hand_detected:
                # Actualizar estela mano izquierda con colores originales transparentes
                self.update_trail(self.left_hand_trail, self.left_hand_x, self.left_hand_y)
                
                # Color dinámico según estado
                if self.octave_multiplier == 2.0:
                    left_color = (200, 0, 200)  # Morado para octava alta
                    left_line_color = (150, 0, 150)
                else:
                    filter_ratio = (self.filter_freq - self.min_filter_freq) / (self.max_filter_freq - self.min_filter_freq)
                    red_intensity = int(120 + 135 * filter_ratio)
                    left_color = (red_intensity, 0, 0)
                    left_line_color = (int(red_intensity * 0.7), 0, 0)
                
                # Dibujar estela con colores originales en overlay (menos transparente y más grande)
                for i, (x, y) in enumerate(self.left_hand_trail):
                    alpha = (i + 1) / len(self.left_hand_trail)
                    trail_color = tuple(int(c * alpha) for c in left_color)  # Colores originales
                    trail_size = max(2, int(alpha * 8))  # Más grande (era 4, ahora 8)
                    cv2.circle(overlay, (x, y), trail_size, trail_color, -1)
                
                # Punto principal con colores originales (no transparente)
                glow_size = hand_circle_size + (12 if self.octave_multiplier == 2.0 else 8)
                outer_color = tuple(int(c * 0.3) for c in left_color)
                cv2.circle(frame, (self.left_hand_x, self.left_hand_y), glow_size, outer_color, -1)
                cv2.circle(frame, (self.left_hand_x, self.left_hand_y), hand_circle_size, left_color, -1)
                
                # Líneas con colores originales en overlay (transparente)
                cv2.line(overlay, (self.center_x, self.center_y), (self.left_hand_x, self.left_hand_y), 
                        left_line_color, line_thickness + 2)
                cv2.line(overlay, (self.center_x, self.center_y), (self.left_hand_x, self.left_hand_y), 
                        left_color, line_thickness)
        
        # Aplicar overlay con transparencia (0.5 = 50% de opacidad para líneas y estelas, menos transparente)
        cv2.addWeighted(overlay, 0.5, frame, 0.5, 0, frame)
        
        # Dibujar indicadores (después del overlay para que no sean transparentes)
        self.draw_recording_indicator(frame)
        self.draw_connection_status(frame)
    
    def send_serial_status(self):
        """Envía estado a ESP32 con manejo de errores mejorado"""
        if not self.serial_connected or not self.serial_port:
            return
        
        with self.serial_lock:
            try:
                if not self.serial_port.is_open:
                    self.serial_connected = False
                    return
                
                note_level = int((self.frequency - self.base_scale[0]) / (self.base_scale[-1] - self.base_scale[0]) * 255)
                note_level = max(0, min(255, note_level))
                
                vibrato_led = int((math.sin(self.vibrato_phase) + 1) * 127.5) if self.vibrato_speed > 0 else 0
                
                filter_led = int((self.filter_freq - self.min_filter_freq) / (self.max_filter_freq - self.min_filter_freq) * 255)
                
                if self.recorder.recording:
                    mode_led = int(128 + 127 * math.sin(time.time() * 10))
                else:
                    mode_led = 255 if self.dance_mode else (128 if self.background_music_enabled else 0)
                
                status = {
                    "type": "leds",
                    "led1": note_level,
                    "led2": vibrato_led,
                    "led3": filter_led,
                    "led4": mode_led
                }
                
                message = json.dumps(status) + '\n'
                self.serial_port.write(message.encode())
                self.serial_port.flush()  # Asegurar que se envíe inmediatamente
                
                self.last_serial_activity = time.time()
                
            except serial.SerialException as e:
                print(f"Error enviando datos seriales: {e}")
                self.serial_connected = False
            except Exception as e:
                print(f"Error inesperado enviando serial: {e}")
    
    def run(self):
        """Ejecuta el theremin con grabación"""
        if not self.stream:
            print("No se pudo inicializar audio")
            return
        
        print("Theremin con grabación funcionando!")
        print("Presiona 'F' para pantalla completa, ESC para salir")
        print("")
        print("CONTROLES ESP32:")
        print("- Potenciometro 1: Volumen maestro")
        print("- Potenciometro 2: Vibrato LFO")
        print("- Potenciometro 3: Sub-oscilador octava baja")
        print("- Potenciometro 4: Velocidad glide")
        print("- Boton 1: Cambiar forma de onda")
        print("- Boton 2: MANTENER 1.5seg = Iniciar/detener GRABACIÓN")
        print("- Boton 3: Activar/desactivar musica MP3")
        print("- Boton 4: Modo danza (deteccion corporal)")
        print("")
        print("CONTROLES TECLADO:")
        print("- G: Iniciar/detener grabación manual")
        print("- R: Intentar reconectar ESP32")
        print("")
        print("VIDEO: Se guardan como archivos MP4 completos en ./recordings/")
        print("REQUISITO: Tener ffmpeg instalado para combinar audio y video")
        print("")
        
        self.stream.start_stream()
        
        fullscreen = False
        last_serial_update = time.time()
        
        try:
            while True:
                ret, frame = self.cap.read()
                if not ret:
                    print("Error leyendo camara")
                    continue
                
                frame = cv2.flip(frame, 1)
                
                if frame.shape[1] != self.width or frame.shape[0] != self.height:
                    frame = cv2.resize(frame, (self.width, self.height))
                
                # Agregar frame a grabación si está activa
                if self.recorder.recording:
                    self.recorder.add_frame(frame)
                    
                    # Verificar si debe parar automáticamente
                    if self.recorder.should_stop_recording():
                        self.toggle_recording()
                
                if self.dance_mode:
                    self.detect_body_pose(frame)
                    self.update_dance_sequence()
                else:
                    self.detect_hands(frame)
                
                self.draw_interface(frame)
                
                current_time = time.time()
                if current_time - last_serial_update > 0.1:
                    self.send_serial_status()
                    last_serial_update = current_time
                
                cv2.imshow('Hand Theremin with Recording', frame)
                
                key = cv2.waitKey(1) & 0xFF
                if key == 27:  # ESC
                    break
                elif key == ord('f') or key == ord('F'):
                    fullscreen = not fullscreen
                    if fullscreen:
                        cv2.setWindowProperty('Hand Theremin with Recording', cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
                        print("Pantalla completa ON")
                    else:
                        cv2.setWindowProperty('Hand Theremin with Recording', cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_NORMAL)
                        print("Pantalla completa OFF")
                elif key == ord('r') or key == ord('R'):
                    if not self.serial_connected:
                        print("Intentando reconectar ESP32...")
                        self.init_serial()
                elif key == ord('g') or key == ord('G'):
                    # Tecla G para grabar manualmente
                    self.toggle_recording()
                    
        except KeyboardInterrupt:
            print("\nInterrumpido por usuario")
        finally:
            self.cleanup()
    
    def cleanup(self):
        """Limpia recursos con mejor manejo de threads"""
        print("Limpiando recursos...")
        self.running = False
        
        # Detener grabación si está activa
        if self.recorder.recording:
            print("Deteniendo grabación...")
            self.recorder.stop_recording()
        
        # Cerrar conexión serial de manera segura
        if self.serial_connected:
            self.serial_connected = False
            
            # Esperar que threads terminen
            if self.serial_thread and self.serial_thread.is_alive():
                self.serial_thread.join(timeout=2.0)
            
            if self.serial_reconnect_thread and self.serial_reconnect_thread.is_alive():
                self.serial_reconnect_thread.join(timeout=2.0)
            
            # Cerrar puerto
            if self.serial_port and self.serial_port.is_open:
                try:
                    self.serial_port.close()
                    print("Puerto serial cerrado")
                except Exception as e:
                    print(f"Error cerrando puerto serial: {e}")
        
        # Resto del cleanup
        if self.pygame_initialized and self.background_music_enabled:
            pygame.mixer.music.stop()
            pygame.mixer.quit()
        
        if self.stream:
            self.stream.stop_stream()
            self.stream.close()
        
        if self.audio:
            self.audio.terminate()
        
        self.cap.release()
        cv2.destroyAllWindows()
        print("Theremin cerrado")

def main():
    """Función principal"""
    try:
        import pyaudio
        import mediapipe
        import pygame
        import serial
        print("Librerías disponibles")
        
        # Verificar ffmpeg
        try:
            result = subprocess.run(['ffmpeg', '-version'], 
                                   capture_output=True, 
                                   text=True, 
                                   timeout=5)
            if result.returncode == 0:
                print("✅ ffmpeg encontrado - grabación con audio habilitada")
            else:
                print("⚠️  ffmpeg no funciona correctamente")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("❌ ffmpeg no encontrado")
            print("   Instala con:")
            print("   sudo apt install ffmpeg  (Linux)")
            print("   brew install ffmpeg  (macOS)") 
            print("   https://ffmpeg.org/download.html  (Windows)")
            print("   La grabación funcionará pero solo video sin audio")
        
        theremin = HandThereminWithRecording()
        theremin.run()
        
    except ImportError as e:
        print(f"Librería no disponible: {e}")
        print("Instalar con:")
        print("   pip install pyaudio mediapipe pygame pyserial")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    main()