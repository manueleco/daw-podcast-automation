# Logic Podcast Automation

Aplicación local de macOS para preparar, mezclar y revisar podcasts multipista. Genera un máster para plataformas y, opcionalmente, un WAV continuo para sincronizar video. Incluye comparación antes/después, marcadores e informe de niveles. El flujo principal no requiere abrir Logic.

## Primer episodio

1. Abre tu compilación de `Logic Podcast Automation.app` en `dist/` y elige **Montaje**. La app incluye Python; requiere `ffmpeg` y `ffprobe` instalados en el Mac.
2. Elige la carpeta de un episodio. Si ya hay cortes, ediciones o comping en Logic, exporta cada canal desde el mismo inicio hasta el mismo final. Los archivos crudos no contienen necesariamente ese montaje.
3. Comprueba los inicios, excluye tomas descartadas y elige **Voz** solo para diálogo dedicado. Deja **Auto** para micrófonos mixtos. En episodios individuales, **Recortar por palmadas en plataformas** está activo por defecto. Desmárcalo si no usaste esas referencias. Puedes confirmar otros límites antes de analizar.
4. Pulsa **Analizar episodio**, elige la intensidad de voz y, si falta un instrumento MIDI, añade su exportación de Logic como audio. Pulsa **Generar máster offline**. Activa la exportación de pistas si vas a llevar la mezcla a Logic.
5. En **Comparar**, pulsa una onda o la gráfica de LUFS y usa Play o la barra espaciadora. Alterna con las letras de cada versión. **Diferencia** amplía la separación de los másteres en LU. Los números amarillos saltan a tres segundos antes de cada cambio. Abre **Ver archivos** para encontrar `master.wav` y `render_report.json`. Un control técnico correcto no sustituye la escucha.

6. Usa **+** y el desplazamiento horizontal para acercarte a una palmada. **Ver todo** restablece la vista. En **Recortar**, arrastra sobre la onda y elige **Quitar selección** o **Conservar selección**. **Crear versión** vuelve a medir el máster y abre la comparación con el anterior. [Cómo revisar los cortes](docs/offline.md#editar-desde-el-reproductor).

La revisión y los informes se guardan en `~/Desktop/LPA`. El render offline entrega también los WAV en `bounce-auto/` en la raíz del proyecto salvo que desactives esa opción. Los recortes del reproductor quedan aparte en la revisión, no sustituyen esas entregas. Si usas almacenamiento en nube, el proveedor podrá sincronizarlos. **Video puede incluir conversaciones previas y posteriores. No lo publiques sin editar.** No se modifican las grabaciones. Conserva las fuentes en su ubicación para volver a mezclar. La pestaña **Logic** sí crea una copia independiente con el sufijo `improved`.

La app muestra la etapa, el avance de mezcla y el tiempo transcurrido. Puedes cancelar el proceso offline. Para comparar dos entregas del mismo montaje usa **Comparar > Abrir revisiones**. En **Opciones** encontrarás permisos, salida, registros y estado. El botón **Leer pistas de Logic** es experimental y no excluye archivos.

Para recuperar las notas de una interpretación, usa **Logic > Modo > Añadir MIDI a una canción**. Selecciona la sesión larga y el proyecto de audio del fragmento. Se crea una copia con pistas MIDI editables en mute. Requiere Logic en inglés y Accesibilidad. [Preparación, tiempos y comprobaciones](docs/offline.md#midi-editable).

Usa **Añadir referencia** para fijar una revisión continua del mismo montaje como pista **V**. Pulsa una palmada para escucharla con un segundo de contexto. **Diferencia** sigue comparando las dos versiones principales. El indicador de clipping corresponde al máster seleccionado. **Antes del limitador** muestra los instantes de mayor nivel en la suma, no necesariamente distorsión en el WAV.

La app mide la suma antes del primer limitador y calcula una atenuación fija por episodio. Si dos canales se refuerzan o tienen polaridad opuesta de forma sostenida, **Comparar** muestra un aviso sin cambiar los faders. Para usar un ajuste manual, indica `bus_trim_db` entre -24 y 0 en `audio-folder-config.json`. Para volver al automático, usa `"auto"`. Con doble entrega, solo plataformas aplica los recortes. El WAV de video conserva el montaje continuo, incluidas las palmadas y los tramos intermedios.

Usa **Sesiones** o **⌘S** para guardar el trabajo antes de cambiar de podcast. Puedes añadir notas, recuperar una versión anterior o guardar una copia. Las sesiones son locales y no duplican los archivos de audio.

- [Guía de operación, configuración, QC y lotes](docs/offline.md)
- [Estado del proyecto](PROJECT_TODO.md)

## Desarrollo en macOS

Se necesita Python 3.11 o posterior y FFmpeg. Con Homebrew, si faltan las herramientas de audio, instala `brew install ffmpeg`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[analysis,app,build]'
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m daw_podcast_automation.gui
.venv/bin/python scripts/build_icon.py
./build-macos-app.command --standalone
```

El paquete de `dist/` incluye la interfaz y el motor de Python, no los binarios externos de FFmpeg. Es una compilación local, no una distribución notarizada. Al reconstruir, conserva fuera de `dist/` cualquier versión que quieras mantener. Sin `--standalone`, el comando genera un lanzador en la raíz que depende del repositorio y de `.venv`.

## Perfiles internos

| Perfil | Integrated | True peak máximo | WAV |
| --- | ---: | ---: | --- |
| podcast-stereo | -16 LUFS | -1 dBTP | 48 kHz, 24 bits, 2 canales |
| podcast-mono | -19 LUFS | -1 dBTP | 48 kHz, 24 bits, 1 canal |

Son objetivos de mezcla configurados en `profiles.py`, no garantías de aceptación por todas las plataformas. El render offline vuelve a medir el archivo final y admite hasta 0,5 LU de desviación.

## Estructura

- `PROJECT_TODO.md`: dashboard rapido del proyecto
- `IN_PROGRESS.md`: frentes activos
- `TODO.md`: backlog priorizado
- `DONE.md`: entregables completados
- `WORKED.md`: aprendizajes que ya funcionaron
- `NOT_WORKED.md`: fallos y fragilidades conocidas
- `AUDIO_STRATEGY.md`: estrategia tecnica para masters publicables
- `BRANCHING.md`: convencion de ramas
- `docs/logic-pro-mvp.md`: definicion del MVP
- `config/podcast-default.yaml`: ejemplo de configuracion
- `src/daw_podcast_automation/`: codigo base del CLI
- `macos/Logic Podcast Automation.js`: launcher GUI para macOS
- `src/daw_podcast_automation/gui.py`: app de escritorio con ventana propia
- `src/daw_podcast_automation/gui_assets/`: interfaz y estilos de la app
- `build-macos-app.command`: builder de la app clickable
- `src/daw_podcast_automation/sessions.py`: historial local de la aplicación
- `.internal/`: notas operativas fuera de commit

## CLI

```bash
source .venv/bin/activate
daw-podcast-automation scan --root "/ruta/a/proyectos"
daw-podcast-automation profile --name podcast-stereo
daw-podcast-automation plan --source "/ruta/episodio.logicx" --profile podcast-stereo
daw-podcast-automation prepare-mix --source "/ruta/episodio.logicx" --profile podcast-stereo --open-in-logic
daw-podcast-automation audio-folder-init --source "/ruta/carpeta-audios" --output "/ruta/audio-folder-config.json"
daw-podcast-automation inspect-episode --source "/ruta/carpeta-audios" --sync-marks
daw-podcast-automation audio-folder-project --source "/ruta/carpeta-audios" --config "/ruta/audio-folder-config.json" --output-root "/ruta/salida"
daw-podcast-automation audio-folder-render --project "/ruta/salida/review-project" --video --project-bounce
daw-podcast-automation audio-folder-batch --source "/ruta/uno" --source "/ruta/dos" --output-root "/ruta/salida"
daw-podcast-automation analyze-track --input "/ruta/track.wav" --report "/ruta/track-analysis.json" --profile podcast-stereo
daw-podcast-automation essentia-analyze-track --input "/ruta/track.wav" --report "/ruta/track-essentia.json" --profile podcast-stereo
daw-podcast-automation compare-analysis-backends --input "/ruta/track.wav" --comparison-report "/ruta/track-compare.json" --profile podcast-stereo
daw-podcast-automation measure --input "/ruta/bounce.wav" --profile podcast-stereo
daw-podcast-automation correct --input "/ruta/bounce.wav" --output "/ruta/bounce-master.wav" --profile podcast-stereo
daw-podcast-automation final-master --input "/ruta/bounce.wav" --output "/ruta/bounce-master.wav" --profile podcast-stereo
daw-podcast-automation logic-marker-list --source "/ruta/copia.logicx"
daw-podcast-automation logic-marker-create --source "/ruta/copia.logicx" --name "Dialogo Intro"
daw-podcast-automation run --source "/ruta/episodio.logicx" --profile podcast-stereo
```

## Logic Pro

**Preparar copia** duplica el paquete o la carpeta de proyecto, ajusta la ganancia base de archivos de voz detectables y permite abrir la copia. No es el motor de mezcla offline. Consolida primero los recursos externos. El bounce con `run` sigue siendo experimental: depende del idioma de Logic, del foco de ventana y de los permisos de Accesibilidad y Automatización del proceso que ejecuta la app. Si falla, exporta un WAV manualmente y usa `final-master`.

Los comandos de marcadores actúan sobre la sesión y el cabezal actuales. Úsalos solo en una copia. No hay escritura automática completa de marcadores por tiempo, curvas de volumen ni inserción de plugins nativos. Los efectos de la mezcla offline están impresos en las pistas exportadas.

## Estado de Essentia

Se anadio una capa opcional `essentia_analyze.py` para explorar:

- `RMS` por ventanas
- `envelope`
- `EBU short-term / integrated / LRA`
- chequeos de QC como `true peak`, clipping potencial y offset DC

Tambien hay un comando `compare-analysis-backends` para contrastar ese backend contra el analisis actual.

Decision provisional:

- mantener `librosa + ffmpeg` como backend principal
- dejar Essentia como backend secundario de research y QC

Motivo:

- el backend actual ya cubre clasificacion, segmentos, marcadores y automation draft
- Essentia aporta cosas buenas, pero en este Mac fallo la instalacion por build nativo y dependencias de toolchain
- no conviene volverlo ruta critica del MVP hasta validarlo sobre episodios reales y un setup estable

## Privacidad y diagnóstico

La app no necesita subir audios. **Actividad** muestra el avance y las rutas locales. Busca `general.log`, `errors.log` y `sessions/` en `~/Library/Logs/Logic Podcast Automation`. La biblioteca de trabajo está en `~/Library/Application Support/Logic Podcast Automation/Sessions`. Configuraciones, informes, sesiones y logs pueden contener rutas absolutas y nombres de participantes. No los publiques. Usa datos sintéticos en pruebas y revisa `git status --short` y `git diff --cached` antes de publicar.
