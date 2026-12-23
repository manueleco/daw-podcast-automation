# Project Dashboard

Este archivo queda como tablero rapido del proyecto. El detalle operativo vive en archivos separados para que sea mas facil mantener foco y evitar ruido.

## Estado rapido

- Producto: `Logic Podcast Automation`
- Versión de prueba local lista para revisión: [guía offline](docs/offline.md).
- Validado: guardado y comparación en la app compilada, exportación de pistas y XML, control de entregas de video, plataformas y edición con palmadas. Sin contraste con imagen.
- MIDI: exportación en copia temporal, recorte, detección de duplicados e importación en mute comprobada al reabrir la canción. [Guía de uso](docs/offline.md#midi-editable).
- Pendiente: previsualizar la selección de instrumentos y contrastar el reloj de cada exportación con ataques de audio.
- Antes de producción en serie: comparar el montaje con un WAV de referencia, escuchar los cambios de voz y validar otro episodio con más canales.
- Rama de trabajo recomendada: `dev`
- Rama estable: `main`

## Tableros

- `IN_PROGRESS.md`: trabajo activo y frentes abiertos
- `TODO.md`: backlog priorizado
- `DONE.md`: entregables completados
- `WORKED.md`: cosas que ya funcionaron y se pueden reutilizar
- `NOT_WORKED.md`: fallos, fragilidades y decisiones a no repetir sin cambiar enfoque
- `AUDIO_STRATEGY.md`: estrategia para llegar a masters publicables
- `BRANCHING.md`: convencion de ramas

## Acuerdos de trabajo

- Los proyectos originales no se tocan.
- Logic trabaja sobre una copia. Offline lee las fuentes y guarda la revisión y los renders por separado.
- El loudness final se corrige en bounce/master, no moviendo ciegamente todos los faders.
- La automatizacion por track o por fragmentos debe salir de analisis medible, no de heuristicas opacas.
- Si Essentia entra, debe hacerlo como mejora real y no como dependencia fragil del camino critico.

## Ideas vigentes

- Mantener la automatizacion final de LUFS siempre en master, no repartir ese target entre tracks.
- Usar ajuste base por archivo o track de voz para alinear speakers antes del bounce.
- Generar primero automation candidates en JSON antes de escribirlos dentro de Logic.
- Si distinguimos speech y musica, usar objetivos distintos por segmento y no una sola regla de ganancia para todo el track.
- Cuando entren plugins, empezar por cadenas fijas de stock plugins para voz y master.
- Mantener la mezcla por carpeta como flujo principal, independiente del control de Logic.
- Usar `review_markers.json` como capa humana de revision y `timeline_events.json` como capa completa para automatizacion futura.
- Usar `audio-folder-render` como preview/master tecnico inicial antes de abrir Logic.

## Notas

- Algunos proyectos de Logic viven como `project folder` con `Audio Files` fuera del `.logicx`; esos assets tambien hay que clonar.
- El intento de instalar `essentia` por `pip` en este Mac fallo por build nativo y dependencias del toolchain.
- El punto mas fragil hoy sigue siendo la automatizacion del bounce via UI scripting y permisos de macOS.
