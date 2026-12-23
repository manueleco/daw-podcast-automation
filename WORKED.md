# What Worked

Este archivo guarda aprendizajes que ya demostraron valor en el proyecto. La idea es no volver a discutir desde cero decisiones que ya tienen evidencia.

## Base del proyecto

- En la importación MIDI, descartar el mapa de tempo entrante y usar el tempo constante de la canción. Verificar los nombres de las regiones y sus mutes al reabrir. Comparar por separado las notas y las muestras PCM con referencias independientes.

- Validar los silencios contra las entradas y la suma procesada antes de recortar. La ganancia puede revelar conteos que una entrada sola clasifica como silencio.
- Para transferir música, importar XML con un rol por pista, no un solo rol compartido. Comprobar regiones, inicio, mute y solo tras reabrir el proyecto guardado. Las pilas cerradas pueden ocultar pistas.
- Para MIDI, contrastar las notas con los ataques de audio, no solo el inicio de la región. Revisar notas sostenidas, pedal y eventos idénticos entre pistas. Si la exportación general está vacía, comprobar la selección de regiones antes de concluir que no hay notas.
- Un MIDI válido con tempo y compás puede no contener ninguna nota. En una copia temporal, seleccionar solo regiones de instrumento y comprobar su mute antes de exportar. No reactivar ninguna pista en el máster. Si se exporta una sola región, comprobar si el primer evento usa el reloj del proyecto o el de esa región.
- Al guardar, Logic puede añadir metadatos de forma de onda al WAV. Para validar una copia importada, contrastar canales, frecuencia, número de muestras y el hash de las muestras PCM, no solo el tamaño del contenedor.

- Para comparar nivelaciones, mantener el instrumento, la suma sin procesar y los cortes idénticos. Comparar LUFS por ventanas además del valor integrado; repetir la comprobación en la app compilada.
- Probar en la interfaz dos recortes consecutivos sobre un episodio sintético: quitar un tramo, conservar otra selección y comparar el video byte por byte con el previo.
- Verificar que el video retiene un tono intermedio eliminado en plataformas. Contrastar la sincronía con una referencia continua antes, durante y después del corte.
- Contrastar el refuerzo de canales con una medición independiente. Probar polaridad opuesta, actividad parcial, una palmada aislada y un pico al final que solo permanece en el video.
- Buscar palmadas en las fuentes sin limitar y contrastar por correlación con el WAV de video al inicio y al final. Verificar las dos copias de entrega byte por byte.

- Un instrumento con notas reales produjo señal al exportar por una salida estéreo disponible en la copia. Comprobar el WAV terminado, restaurar la salida, alinear con la entrada real del montaje y verificar la señal dentro de los cortes.
- La prueba de `dist/levels/` con dos revisiones largas verificó transporte, comparación en LU y acceso a fragmentos. Revisar la interfaz también en ancho reducido.

- El repo con CLI Python funciona bien como base para iterar rapido antes de invertir mas en UI.
- El `venv` local evita ensuciar el Python global del equipo.
- La separacion entre `prepare mix`, `logic bounce` y `final master` hace el flujo mas facil de depurar.
- Mantener los proyectos originales intactos y trabajar sobre copias sigue siendo la decision correcta.

## Loudness y master final

- Medir una toma antes de sumar y volver a medir el fragmento en cada entrega permite distinguir una entrada al límite de una sobrecarga del WAV. Comparar por separado las voces y los ataques de instrumentos.
- Antes de cambiar el bounce en la copia, anotar destinos y resolución. Restaurar los valores observados, cancelar y volver a abrir el panel para comprobarlos. En la prueba local persistieron sin hacer otra exportación. No fijar una resolución o destino universal.

- `ffmpeg loudnorm` funciona bien para medir `integrated LUFS`, `true peak` y corregir el master final.
- La correccion posterior al bounce es una ruta razonable para cerrar el target de entrega.
- Para podcast stereo, `-16 LUFS` y `<= -1 dBTP` siguen siendo una base practica.
- El ajuste final conviene hacerlo sobre el master/bounce, no repartiendo el target global entre tracks.

## Analisis de audio

- `analyze-track` con `librosa + ffmpeg` ya genera datos utiles por ventanas.
- El JSON con ventanas, segmentos, marcadores y `automation_draft` es una buena base antes de tocar Logic.
- Separar `speech`, `music` y `other` es necesario para no nivelar todo con la misma regla.
- El analisis por ventanas permite detectar fragmentos bajos/altos mejor que una sola medicion por archivo.
- El modo offline reconstruyó una grabación larga de varias tomas sin depender de Logic. La referencia de tiempo provino de los marcadores AIFF, no del orden de archivos.
- La mezcla previa y el máster coincidieron en cuatro ventanas de correlación. El WAV final pasó los objetivos de loudness y pico; el montaje sigue sujeto a revisión.
- Se probó la ventana nativa con un WAV sintético a 720, 1024 y 1380 px. El ejecutable compilado completó un lote con exportación de pistas.
- Consolidar markers reduce el timeline crudo a una lista de revision mucho mas manejable.
- `audio-folder-render` funciona como ruta tecnica offline: mezcla tracks habilitados, genera preview, mide y crea master a target de loudness.

## Logic Pro

- Abrir proyectos desde CLI funciona.
- Abrir `Marker List` desde UI scripting funciono en Logic Pro real.
- Crear un marker en el playhead actual y renombrarlo por Accessibility funciono.
- Los logs por sesion ayudan a saber exactamente en que etapa fallo el flujo.

## Desktop app

- La prueba de cancelación detuvo el análisis y permitió volver a analizar y renderizar en la misma ventana. El selector A/B de desarrollo cargó dos revisiones largas y alternó entre ellas.
- La prueba local `--check-review` del paquete cargó ambas revisiones, leyó las dos ondas, validó los tiempos de corte y decodificó muestras sin reproducirlas. La vista se comprobó en WebKit a 720 y 1380 px.
- En una copia abierta, `AppBridge.logic_tracks` verificó la ruta y leyó cinco cabeceras sin truncar. Coincidieron con el mezclador de Logic: M y S apagados en las cinco. La pista MIDI no forma parte del render offline de cuatro archivos.
- Para comprobar nivelación, contrastar las mismas ventanas de 3 s en la suma, la mezcla procesada y el máster. Trasladar las etiquetas de voz según recortes de entrada, posición y cortes. Medir P90 menos P10 y porcentaje dentro de ±3 LU de la mediana; no confundirlo con LRA global ni con voz aislada.
- Transporte completo: la prueba del paquete también verifica avance, duración y pausa al 60 % de cada WAV con volumen interno cero. Se probó acceso directo a un punto posterior a los 36 minutos.

- La app con ventana propia es mejor que el launcher con dialogs sueltos.
- Los logs embebidos hacen que los errores sean mas faciles de compartir y revisar.
- El bloqueo para no lanzar dos procesos a la vez evita errores por ejecuciones simultaneas.

## Repo y trabajo

- Separar `PROJECT_TODO.md`, `IN_PROGRESS.md`, `TODO.md` y `DONE.md` mejora el contexto del proyecto.
- Mantener `runtime-logs/`, `.internal/`, `.venv/` y bundles `.app` fuera del commit es importante para repo publico.
