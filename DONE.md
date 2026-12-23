# Done

## Producción offline

- Logic: transferencia de regiones MIDI a otra copia de la canción, con desfase, pedal, deduplicación, pistas en mute y comprobación después de guardar y reabrir.

- Guardar desde la barra y el teclado, con historial local y protección de sesiones parciales.
- Exportación en Comparar de una interpretación y sus pistas a 48 kHz con XML para Logic. Tercera entrega opcional con cortes interiores y marcas de sincronía verificadas.

- Diagnóstico por canal de muestras al límite. Los puntos se recalculan al cortar, se miden en el WAV y se pueden escuchar desde Comparar.
- Contraste local de tomas de Logic contra una referencia continua con `audit-sources` o desde la app. Sin cambios en las grabaciones ni en las preferencias de exportación.

- Transporte con salto y reproducción en una sola orden. Espacio funciona también sobre la regla y el desplazamiento horizontal.
- Publicación de WAV en discos sin enlaces duros, sin sobrescribir archivos. Se mantiene una copia independiente para el video continuo.
- Pausas largas con contexto previo y detección opcional de avisos y regresos con transcripción local y silencio común. Sin transcripción no se recortan frases.
- Se retiró el de-esser automático tras aislar picos extremos con ganancia de entrada positiva. El control de suma conserva el límite de seguridad.

- Biblioteca local de sesiones con búsqueda, notas, versiones, posición de escucha y recuperación en pausa. Datos y registros fuera del repositorio.

- Doble entrega en `bounce-auto`: plataformas con cortes y video continuo. Búsqueda opcional de referencias de sincronía, confirmación previa y recuperación de extremos comunes.
- Margen automático por episodio antes del primer limitador, ajuste manual y avisos de refuerzo o polaridad opuesta entre canales.
- Nivelación por segmentos como alternativa a las tres curvas. Comparación C/D en `dist/dual/` con instrumento, mezcla sin procesar y cortes idénticos.
- Margen adaptativo para las palmadas, tercera pista de referencia sin cortes y control de escala máxima y picos previos al limitador.
- Palmadas automáticas en plataformas, marcas en el reproductor, zoom sincronizado y ediciones manuales en versiones independientes con nueva medición de LUFS y pico real.
- Menú Opciones para salida, registros, permisos y estado. Etiquetas sin punto medio. CLI `inspect-episode` con salida JSON y búsqueda opcional de palmadas.

- Nivelación suave de diálogo con tres intensidades. Curvas por pista en el informe y protección de canales mixtos cuando hay micrófonos dedicados.
- Instrumento de Logic exportado como audio con posición y ganancia independientes, cortes compartidos y rechazo de silencio.
- Comparación temporal B/C: LUFS de 3 s, referencia sin procesar, diferencia en LU y curva de ganancia. Prueba de transporte en la app compilada.

- Reproducción local de los WAV completos con reloj compartido A/B, selección de mezcla sin procesar, volumen de escucha, navegación de cambios y atajos de teclado.
- Icono vectorial integrado en la cabecera y el paquete. Regeneración con `scripts/build_icon.py`.

- Comparación A/B por forma de onda, reloj original y editado, cortes navegables y selección explícita de renders. Prueba del paquete sin reproducir audio.
- Consulta experimental de cabeceras M/S de Logic mediante Accesibilidad, sin modificar controles ni decidir qué archivos entran en la mezcla.

- Lectura de alternativa activa y medios usados de Logic. Confirmación manual de muteos mediante captura guardada y selección de archivos.
- Detección conjunta de pausas largas, recortes opcionales sincronizados y marcadores ajustados a la edición.
- Entrega versionada de WAV en `bounce-auto`, fuera del paquete y excluida al escanear y clonar.
- Etapa, temporizador, progreso de mezcla, cancelación offline y selector de revisiones de la sesión.

- Montaje con tiempos AIFF/BWF, inicios manuales y fundidos cortos. Revisión v2 con marcadores y puntos globales.
- Análisis por bloques, WebRTC VAD y procesamiento separado para voz dedicada, micrófonos mixtos y música.
- Mezcla, comparación, exportación de pistas individuales, normalización, verificación del WAV y conservación de versiones anteriores.
- Selección de tomas, roles, tiempos y niveles en la ventana. Escucha A/B por marcador o cursor.
- Lotes con resumen incremental y continuación después de errores individuales.
- App local en `dist/`, pruebas sintéticas en `tests/test_offline.py` y comparación temporal en `scripts/compare_timing.py`.
- Guía de operación y límites en [docs/offline.md](docs/offline.md).

## Base del proyecto

- Repo creado e inicializado con Git.
- Estructura base del proyecto creada.
- Documentacion base del MVP creada.
- Archivo interno ignorado por Git preparado.
- Targets iniciales de loudness definidos para podcast.

## CLI y pipeline

- CLI inicial en Python montado.
- Runner base para abrir Logic Pro y disparar bounce creado.
- Medicion real con `ffmpeg loudnorm` integrada.
- Correccion automatica de loudness integrada.
- Comando `prepare-mix` anadido.
- Primera pasada de ganancia base por archivo de voz antes del bounce anadida.

## Desktop app

- Launcher macOS con dialogs nativos anadido.
- Builder para generar la app macOS clickable anadido.
- Launcher actualizado para correr visible en Terminal.
- Desktop app con ventana propia y logs embebidos anadida.
- UI renovada con nombre visible `Logic Podcast Automation`.
- Launcher y bundle macOS renombrados a `Logic Podcast Automation.app`.
- UI rehecha con layout mas limpio tipo app macOS y sin tipografia cursiva.
- Reordenado el tab principal como flujo visible: fuente, configuracion, revision y entregables.
- Mantenidas las demas herramientas como tabs dentro del mismo frame para no perder contexto.
- Reconstruida `Logic Podcast Automation.app` con el layout actualizado.
- Default de salida cambiado a `~/Desktop/LPA`.
- Logic flow reforzado para crear siempre una copia `nombre original improved` sin tocar el original.
- Branding minimo anadido: marca LPA, hero renovado, paleta azul/tinta e icono propio para la app.
- Logic flow usa `~/Desktop/LPA` como fallback si la UI manda salida vacia.
- Errores de permisos al copiar desde CloudStorage ahora muestran una guia concreta en vez de `Operation not permitted` crudo.
- Boton de permisos anadido para pedir acceso por selector nativo, probar lectura de fuente y escritura en `~/Desktop/LPA`.
- Con la configuración en blanco se detectan las pistas. Una ruta explícita inexistente sí se reporta.
- `ffmpeg` y `ffprobe` ahora se resuelven aunque la app se abra con PATH minimo.
- Logic flow desde CloudStorage copia primero dentro del proceso de la app y luego ejecuta el CLI sobre esa copia local.

## Analisis

- Comando `analyze-track` preparado con `librosa` como dependencia opcional.
- `Analyze track` ampliado con `RMS`, `short-term loudness`, clasificacion heuristica, segmentos, marcadores y automation draft en JSON.
- Capa opcional `essentia_analyze.py` anadida para research de `RMS + envelope + EBU short-term + QC`.
- Comando de comparacion entre backends anadido para contrastar el analisis actual con la ruta Essentia.
- Primer `audio folder mode` anadido para generar config de tracks y review project con timestamps ordenados.
- `audio-folder-project` ahora genera `review_markers.json` con markers consolidados para revisar menos ruido que el timeline completo.
- `audio-folder-render` anadido para crear `preview_mix.wav`, `master.wav` y `render_report.json` desde un review project.
- El render offline mide y corrige el master final con el perfil de loudness seleccionado.

## Observabilidad y Logic

- Logs persistentes anadidos en `runtime-logs/` para general, errores y sesiones.
- Marker List validado en Logic Pro real: abrir lista, crear marker y renombrarlo por Accessibility.
