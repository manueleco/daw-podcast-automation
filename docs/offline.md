# Producción offline

## Sesiones de trabajo

1. Pulsa **Guardar** o **⌘S**. La primera vez pide nombre y notas. En una sesión abierta añade una revisión al historial. Si no se pudo recuperar todo, ofrece guardar una copia. No hay guardado automático.
2. Busca por nombre o notas y selecciona una sesión. El resumen muestra las revisiones abiertas al guardar. Usa **Guardados anteriores** si hay varias versiones y pulsa **Retomar**. El transporte vuelve al punto guardado en pausa. No se inicia un proceso ni se abre Logic.
3. **Guardar cambios** añade una versión sin borrar las anteriores. **Guardar copia** crea otro historial. Si otra ventana cambió la misma sesión, vuelve a abrirla o guarda una copia.

Se conservan los campos de trabajo, tomas seleccionadas y excluidas, niveles, límites, referencias al instrumento y revisiones, cola, pestaña y posición de escucha. Antes de volver a renderizar revisa la casilla de cortes manuales y la de entrega. Una sesión no es una copia de seguridad de las grabaciones, una captura del estado interno de Logic ni una forma de reanudar un render interrumpido. Si faltan archivos, restaura las carpetas o vuelve a seleccionarlas.

La biblioteca SQLite se guarda solo en la cuenta local de macOS, en `~/Library/Application Support/Logic Podcast Automation/Sessions`. No contiene los WAV. Los datos pueden incluir rutas y notas privadas. No subirlos al repositorio ni usar un destino particular de pruebas como ruta predeterminada.

## Exportar desde Comparar

Selecciona el máster editado, no la pista V. Usa **Recortar y exportar**. Introduce tiempos del montaje original, no del reproductor de plataformas. Si no hay un video continuo asociado, añade la referencia sin cortes del mismo montaje. Los archivos deben estar disponibles localmente. El proceso usa FFmpeg y los componentes de audio locales, sin servicios de transcripción.

- **Música y pistas**: selecciona una sola toma de 3 segundos a 15 minutos. Escucha el ataque y deja la cola completa. La app no elige ni titula canciones. La mezcla de escucha usa ganancia estática y fundidos, no el limitador del podcast. `Referencia.wav` conserva la mezcla del video. `Pistas` contiene las fuentes a 48 kHz en coma flotante, no instrumentos separados de una mezcla. Una pareja casi idéntica en la revisión (correlación absoluta de al menos 0,999, cobertura desde 90 %) deja la segunda pista en `Alternativas`. Comprueba la elección en el fragmento.
- Para continuar en Logic, importa `Logic/Composicion.fcpxml` desde **Archivo > Importar > XML de Final Cut Pro** y guarda un proyecto nuevo incluyendo los audios. El XML apunta a rutas locales absolutas de copias estéreo con los niveles de la premezcla. Si mueves la carpeta, vuelve a enlazar las copias. No sumes la referencia ni las alternativas. Si hay una sola fuente, no se puede recuperar por separado lo que ya está mezclado. La app no escribe binarios de Logic ni extrae notas MIDI de un WAV.
- **Con cortes y palmadas**: verifica el golpe inicial en V. Confirma la segunda marca solo si existe; sin ella se conserva el fin previsto. La app propone las marcas cuando son únicas por mitad. Deja 480 ms antes del golpe y 650 ms después del último, según el espacio disponible. Conserva los cortes manuales y técnicos. Restaurar pausas automáticas evita perder conteos o colas. No sustituye al video continuo para sincronizar con una cámara sin editar.
- Esta tercera entrega exige estéreo PCM de 24 bits a 48 kHz, -16 LUFS con tolerancia de 0,5 LU y el techo de pico del perfil. Se comparan 100 ms de audio sin cambios en cada marca y se publica un JSON de tiempos y medidas. No corrige una mala elección de golpe ni garantiza sincronía con una imagen no verificada.

CLI: `export-performance --plan plan.json --output CarpetaNueva` acepta `{"start":10,"end":30,"reference":"video.wav","tracks":[{"name":"Piano","path":"piano.wav","offset_seconds":0,"gain_db":0}]}`. Omitir `gain_db` conserva una alternativa. `export-sync --input video.wav --cuts cortes.json --mark 2 --mark 98 --output sincronizado.wav` usa intervalos como `[[0,1.5],[30,35],[99,100]]` en segundos del video continuo, sin trasladar la referencia. El JSON de resultados sale por la consola.

### MIDI editable

El XML transporta audio. **Logic > Modo > Añadir MIDI a una canción** recupera las notas de las regiones MIDI de la sesión larga. No transcribe un WAV ni copia instrumentos, presets, ruteos o plugins. Para el máster offline conserva el audio del instrumento.

1. Guarda la canción de audio como proyecto de Logic con medios consolidados, sin regiones MIDI, con tempo constante y desde el compás 1. Usa la vista Tracks y el LCD Beats & Project. Deja visibles transporte, Mute y Solo. Las pilas cerradas o las regiones ocultas pueden quedar fuera.
2. Cierra los proyectos abiertos. Usa Logic en inglés, con Accesibilidad para la app. Elige la sesión larga en **Proyecto original**, una salida externa a ambos proyectos y la canción de audio en **Canción de destino**. Necesitas espacio temporal para copiar la sesión completa.
3. Revisa **Inicio** y **Fin** en segundos (3 a 900 s de duración). Se proponen los valores de `export.json` si está junto al proyecto o un nivel arriba. **Desfase MIDI** se suma a ambos límites: si el montaje empieza 2 s después del inicio de Logic, usa 2. Un desfase fijo no compensa ediciones interiores ni deriva de reloj.
4. Pulsa **Crear copia con MIDI en mute**. No escribas ni cambies de ventana mientras se manejan los diálogos. Solo en la copia temporal se quita el mute de pistas con regiones MIDI visibles para exportar la selección. La app aplica los cambios de tempo del archivo fuente, recorta las notas al intervalo y cierra las notas y el pedal al final. Pistas con eventos idénticos tras el recorte se incluyen una sola vez.
5. Se abre la nueva canción con las pistas MIDI silenciadas. Antes de indicar éxito se comprueban las regiones en el primer compás y los estados M/S de las pistas tras guardar y reabrir. Se conservan `Notas.mid` y `midi.json` con tiempos, notas por pista y duplicados. Para escuchar una interpretación, asigna el instrumento deseado y silencia antes su audio de referencia.

**Revisión:** compara ataques al inicio y al final contra el audio. El primer evento de una selección de Logic puede usar el reloj de la región. El mute no certifica la sincronía. Si falta un instrumento, revisa la visibilidad y el mute de regiones en una copia de la sesión larga.

**Si se interrumpe:** revisa Actividad y el diálogo de Logic. Sin `midi.json` la entrega no está confirmada. Puede quedar una carpeta `Consulta` con la copia temporal. Cierra esa copia antes de descartarla. Al repetir se crea una salida distinta, sin sobrescribir la anterior.

Al cambiar de compilación, macOS puede volver a solicitar acceso a un disco extraíble. Que el lector tarde más de 20 segundos no significa que se hayan perdido archivos. Comprueba el aviso del sistema y la conexión del disco, luego usa **Sesiones > Retomar**. La app reutiliza la lectura pendiente en vez de iniciar otra para la misma carpeta. El permiso concedido a Terminal no demuestra que la aplicación abierta desde Finder tenga acceso.

Para verificar la recuperación desde la biblioteca local, ejecuta el binario con `--check-session ID_LOCAL` en una sesión guardada en Comparar con dos másteres. Prueba la sesión y el reproductor en silencio, no los permisos de Finder. No incluyas el identificador real en la documentación.

## Elegir material

| Material disponible | Ruta apropiada |
| --- | --- |
| Canales ya editados | Exportar WAV o AIFF de igual duración con silencios iniciales intactos. Es la vía más fiel al montaje. |
| Tomas crudas de Logic | Elegir la carpeta que contiene `Audio Files` o indicar la ruta del paquete con `Media/Audio Files`. Revisar exclusiones, recortes e inicios. |
| Solo un bounce ya mezclado | Medir y corregir el WAV con `final-master`. Un estéreo no recupera los micrófonos aislados. |
| Proyecto nativo para seguir editando | Usar **Logic > Preparar copia**. Los efectos offline no se escriben en esa copia. |

Descarga los archivos de nube antes de empezar. **Opciones > Permisos** abre el selector de macOS y prueba lectura y escritura; no concede acceso por sí solo ni valida todos los recursos. Para la vía offline no hace falta enviar teclas a Logic. Si la nube bloquea el proceso, trabaja con una carpeta local completa, no solo el archivo de proyecto.

## Montaje

Cuando hay un proyecto de Logic se lee la alternativa activa de `Resources/ProjectInformation.plist` y su lista de medios en `Alternatives/NNN/MetaData.plist`. Si existe `AudioFiles`, solo se proponen esos medios. No se mezclan automáticamente otras alternativas. Si falta información, comprueba los medios manualmente. Despliega **Revisar muteos** para ver la captura guardada, si existe. Puede ser antigua o mostrar solo una parte del mezclador.

**Archivo usado no significa pista audible.** Revisa Mute, Solo, salidas, pistas auxiliares, regiones individuales y automatización. Desmarca los archivos completos que no deben sonar. En JSON se aceptan `muted: true` y `enabled: false`. Si el mismo archivo se utiliza en varias regiones y solo algunas suenan, exporta canales desde Logic o utiliza un bounce de la mezcla. Para CLI/lotes confirma explícitamente la selección revisada en la raíz del JSON con `"selection_confirmed": true`. Si cambia la alternativa activa, revisa el montaje de nuevo.

### Consultar M y S (experimental)

Abre el proyecto en Logic con las cabeceras visibles. En **Logic** o **Montaje > Revisar muteos** pulsa **Leer pistas de Logic**. Si falta autorización, revisa **Ajustes del Sistema > Privacidad y seguridad > Accesibilidad** para la app que ejecutas. No hace falta para comparar másteres. La consulta no abre Logic, no pulsa controles y no cambia archivos. Es una lectura puntual: actualízala tras cualquier cambio.

Solo se muestran controles reconocibles por Accesibilidad. **Sin dato** no equivale a **no**. Se rechaza una ruta de proyecto diferente cuando Logic proporciona el documento. Si no se conoce, se muestra la ventana sin validar. Verifica siempre la alternativa. La lista puede ser parcial; no detecta muteos de regiones, buses, automatización ni el resultado de enrutamiento. No asocia una pista a un archivo por posición o nombre. La imagen guardada es una referencia independiente. [Muteo de pistas y regiones en Logic](https://support.apple.com/en-ca/guide/logicpro/lgcp2217b80d/mac).

**Leer tomas** detecta WAV, AIFF, CAF, MP3, M4A y FLAC. Si existe `Audio Files`, tiene prioridad. Se excluyen carpetas de bounces, exportaciones y másteres. Un archivo equivale a una pista de revisión, no necesariamente a un canal de Logic. Desmarca archivos alternativos, referencias y duplicados. Cambiar de carpeta o volver a leer tomas descarta cambios sin analizar.

- `aiff`: usa marcadores MARK con Timestamp en muestras y, si existen, Start/End para recortar.
- `bwf`: usa TimeReference de bext en WAV RIFF. No deduce cambios de día.
- Con metadatos compatibles toma el inicio válido más temprano como cero. Para tomas sucesivas de un mismo nombre base con sufijos `#NN`, aplica fundidos lineales en solapes de hasta 50 ms. Un solape mayor exige revisión.
- `aligned`: si no hay marcas y las duraciones coinciden dentro de 50 ms, propone inicio común. No implica sincronización demostrada.
- `manual`: indica `offset_seconds` no negativo para cada archivo activo. Los recortes son posiciones dentro del original; el inicio es la posición del fragmento recortado en el episodio. Se conserva el silencio anterior. Al editar la tabla, los tiempos visibles pasan a ser explícitos.
- Con duraciones dispares sin marcas, marcas mezcladas, posibles tomas repetidas o datos parciales, revisa y confirma los inicios. La CLI y los lotes no confirman por ti.

Los metadatos de grabación no describen cortes posteriores, regiones silenciadas, cambios de tempo, automatizaciones, buses ni plugins de Logic. Para verificar sincronía con vídeo usa una referencia PCM del mismo montaje, no solo un MP3.

## Ajustes por pista

Usa **Voz** solo con un micrófono dedicado: incluye filtro de graves a 75 Hz, expansión suave y compresión 2:1 en toda esa pista. **Auto** no usa esos filtros. Con las curvas de nivelación normales, cuando hay pistas de voz dedicadas, las mixtas quedan sin corrección por fragmentos. Si solo hay pistas mixtas, Auto admite atenuación con alta actividad vocal estimada, sin realce. **Por segmentos** es la excepción descrita más abajo. **Música** no sigue el nivel de los locutores. El nivel base por rol y el procesamiento de la suma siguen aplicándose. Las etiquetas son estimaciones, no separación de fuentes.

| Rol JSON | Ganancia base |
| --- | ---: |
| auto, speech | 0 dB |
| music | -8 dB |
| sfx | -6 dB |
| noise | -24 dB |
| other | -10 dB |

El nivel manual en dB se suma a la base. Desactivar **Nivelar fragmentos de voz** elimina la compensación común, los filtros y la curva de voz, no las bases por rol, el nivel manual ni el cierre del máster.

La configuración es opcional. **Crear plantilla** escribe un JSON externo; no reemplaza ficheros. Para pasarla por CLI usa `audio-folder-project --source "..." --config "..."`. Ejemplo para dos archivos con inicios conocidos:

```json
{
  "project_name": "Episodio de prueba",
  "tracks": [
    {"path": "Audio Files/a.wav", "role": "speech", "gain_db": -1, "offset_seconds": 0},
    {"path": "Audio Files/b.wav", "role": "music", "gain_db": 0, "offset_seconds": 8.5}
  ]
}
```

También se admiten `enabled: false`, `trim_start_seconds` y `trim_end_seconds` con inicio explícito. No reutilices una configuración con rutas absolutas de otro episodio.

## Análisis y mezcla

1. **Analizar episodio** crea una carpeta nueva. El límite de archivos es solo para pruebas: también limita las pistas que entrarán al máster. No lo uses para la entrega completa.
2. FFmpeg decodifica por bloques para el análisis a 16 kHz mono. Librosa y WebRTC VAD estiman contenido. RMS se calcula por ventanas de 250 ms por defecto. Los valores momentary y short-term proceden de la traza EBU de FFmpeg sobre la fuente, no de normalizar cada ventana a -16 LUFS.
3. En ventanas de voz elegibles, la curva combina LUFS momentáneos (75 %) y de corto plazo (25 %), calcula la desviación respecto a la mediana de la pista y suaviza las correcciones. Vuelve a 0 dB fuera de esos tramos. La curva se guarda en `tracks[].ride` como pares de segundos originales y dB. Es distinta del borrador de análisis, de los filtros, de la ganancia común y del ajuste estático por locutor (±4 dB).
4. **Generar máster offline** procesa por bloques, limita la suma y normaliza con loudnorm en dos pasadas. Mide de nuevo y, si hace falta, vuelve a intentar una vez. Verifica canales, frecuencia, duración (±50 ms), LUFS (±0,5) y pico verdadero. Si la mezcla es silenciosa, cambia la fuente o falla la validación final, no se acepta un máster nuevo.
5. Cada render posterior correcto va a una subcarpeta `render-*`. En **Montaje** la carpeta que contiene `audio_project.json` abre el informe más reciente. Puedes cambiar `tracks[].gain_db` y `bus_trim_db` en `audio-folder-config.json` sin repetir el análisis. Cambios de contenido, tiempos o roles requieren una revisión nueva. Versiones anteriores a esquema 2 se vuelven a analizar.

**Margen de la mezcla.** Con `"bus_trim_db": "auto"` o sin esa clave, el render mide el pico de muestra de la suma flotante completa, con la ganancia, los filtros y las curvas de cada pista. Si supera -2 dBFS, atenúa toda la suma hasta ese nivel, redondeando la atenuación hacia arriba en décimas de dB. No sube niveles bajos. Si requiere más de 24 dB se detiene. La pasada automática usa unos 1,38 GB temporales por hora a 48 kHz estéreo. Un número de -24 a 0 conserva el ajuste manual; usa 0 para repetir la conducta anterior. El margen no se imprime en los stems ni en la referencia sin procesar.

La medición incluye las palmadas aunque luego se recorten. Si el video recupera extremos adicionales, se calcula de nuevo con esos extremos. Los informes `qc` y `video` indican `bus_trim_mode`, `bus_trim_db`, `untrimmed_peak_dbfs` y `channel_pairs`. El pico previo se expresa en dBFS, no en dBTP. La normalización final puede volver a limitar: verifica ambos WAV y escucha los ataques.

**Coincidencias entre canales.** Se compara cada par de pistas ya alineadas después de los faders, en ventanas completas de medio segundo sin componente continua. Ambas deben superar -65 dBFS RMS. Se avisa si la correlación a retardo cero alcanza al menos 0,98 en valor absoluto con el mismo signo durante 5 s acumulados y el 90 % de las ventanas de la pista más activa. Se muestran las pistas implicadas y la mediana del cambio de RMS frente a la más fuerte de cada ventana. Es un aviso: una captura intencionalmente compartida también puede coincidir. No se silencian canales, no se invierte polaridad y no se corrigen desfases. El margen depende de la suma real, no del número de pares.

**Intensidad de voz** afecta la curva, no la meta de entrega. También se admite en lotes.

| Opción | CLI `--intensity` | Límites | Velocidad máxima |
|---|---|---|---|
| Natural | natural | -3 a +2 dB | 3 dB/s |
| Equilibrada (por defecto) | balanced | -5 a +3,5 dB | 5 dB/s |
| Intensiva | intensive | -7 a +5 dB | 7 dB/s |
| Por segmentos | segments | -4 a +3 dB | Rampas por tramo |

**Por segmentos** reproduce el método de B y D. En vez de la curva continua, aplica el 70 % de la sugerencia de ganancia a tramos de voz elegibles de al menos medio segundo, también en pistas **Auto** aunque haya voces dedicadas. Revisa música, risas y voces superpuestas: la ganancia afecta todo lo que suena en ese micrófono. **Equilibrada** sigue siendo la opción inicial. Para comparar, conserva fuentes, instrumento, posición, ganancia, perfil y cortes.

### Interfaz de grabación

Al leer tomas, Montaje puede mostrar la interfaz guardada en la alternativa activa de Logic. Es una pista para revisar el montaje, no una identificación de cada toma. Solo se reconocen algunas etiquetas dobles de Scarlett en los primeros 2 MiB de `ProjectData`. Si faltan o hay modelos distintos, no se propone ninguno. Este dato no asigna voces ni modifica niveles. Dos entradas consecutivas pueden ser instrumentos diferentes: comprueba las pistas por separado antes de cambiar el balance.

### Instrumento MIDI de Logic

1. En la copia, revisa las notas, M/S, salida y posible duplicación en otros canales. Una región MIDI no es audio. Si la salida original está deshabilitada, usa una salida estéreo válida en la copia y restaura el ruteo después de exportar.
2. Selecciona solo el instrumento. En **File > Export > 1 Track as Audio File** usa WAVE desde inicio hasta fin del proyecto, efectos de inserción activos, volumen/pan incluidos y Normalize Off. Verifica señal y duración. Los retornos auxiliares no están garantizados. No añadas un instrumento que ya venga impreso en la mezcla salvo que busques reforzarlo.
3. Analiza o elige la revisión y abre **Instrumento MIDI de Logic**. Añade el WAV, indica cuántos segundos del inicio del WAV preceden al montaje y ajusta la ganancia adicional. Por ejemplo, si el audio empieza 48 s después del inicio de Logic y se descartan 34,52 s de entrada, indica 82,52 s. No es un valor universal.
4. El instrumento comparte cortes, se limita al montaje y no recibe nivelación de voz ni la compensación común. La suma sin procesar incluye la exportación a su nivel de archivo. El render rechaza una pista vacía o ya seleccionada por ruta. Un solo instrumento adicional por render individual; no se adjunta a un lote ni se sintetiza un archivo .mid. Se debe volver a elegir para otro render.

```bash
.venv/bin/daw-podcast-automation audio-folder-render --project "/ruta/revision" --intensity balanced --instrument "/ruta/piano.wav" --instrument-start 82.52 --instrument-gain 0
```

## Palmadas y dos entregas

1. En **Montaje**, pulsa **Leer tomas** y revisa la selección. Con **Recortar por palmadas en plataformas** activo (por defecto en la app; en CLI, `audio-folder-render --auto-claps`), al generar un episodio se comprueban los primeros y últimos 90 s de las tomas originales, como máximo la mitad por extremo. No se aplica por lote. Para una propuesta manual antes de analizar, abre **Palmadas y límites para plataformas > Buscar palmadas**. Los límites de entrada ya confirmados tienen prioridad y quedan fuera del reloj de la revisión.
2. Se buscan golpes aislados, no aplausos de público. Si hay varias tomas sin recortar, alineadas y de la misma duración, se exige coincidencia en al menos dos dentro de 40 ms. No cuenta el instrumento adicional. El margen se calcula con ventanas RMS de 10 ms y requiere una pausa común de 70 ms. Se busca la caída de la palmada inicial y se reserva hasta 240 ms antes de la siguiente entrada. En el cierre se busca una pausa hacia atrás para respetar la música. Si se detecta una entrada durante la caída o falta una pausa segura, se omite ese extremo. El método no identifica palabras ni separa voz y reverberación. Si no queda al menos medio episodio se omite el recorte automático. Una edición manual superpuesta tiene prioridad. Revisa los extremos: un golpe musical puede parecer una palmada. Las referencias usadas quedan en `qc.cuts[].clap_seconds` y en **Comparar**. Las de reanudación ya anotadas no causan cortes internos.
3. **Generar también audio continuo para video** está activo inicialmente en la app. En CLI añade `--video` al render o lote. `master.wav` aplica los límites confirmados y los cortes internos solicitados. `video.wav` omite los cortes internos y restaura los extremos comunes, ajustando la posición del instrumento. Los dos usan el mismo perfil. Si no hay ediciones, pueden ser idénticos.
4. Si hay recortes de entrada distintos, desfases o duraciones incompatibles, no se reconstruyen los extremos: exporta canales completos y alineados o desactiva video. No se pueden recuperar secciones ausentes del audio fuente. El WAV de video puede contener conversaciones privadas antes y después de la grabación. Es para montaje, no para publicación directa.

El informe guarda `video.montage_start_seconds`, `video.duration_seconds`, `video.cuts` vacío y `video.final_measurement`. Para ubicar una frase en el WAV continuo, suma al tiempo de plataformas el inicio del montaje y la duración de todos los cortes anteriores. Coteja ambas referencias con la imagen para detectar deriva.

## Pausas y cortes

Los silencios se miden antes del procesamiento en ventanas de 50 ms de los canales de entrada convertidos al formato de salida. Todos los archivos activos deben permanecer por debajo de -65 dBFS RMS y -53 dBFS de pico durante al menos 5 segundos. No se mide solo la suma, que podría cancelarse por fase. La detección no distingue automáticamente una pausa dramática de un error.

- Sin recortes, la lista de marcadores prioriza las pausas para escucharlas. Es la opción recomendada para vídeo.
- **Acortar silencios** o `--shorten-silence` deja un segundo en cada extremo. Se aplica el mismo corte a comparación, mezcla y pistas, con fundidos de 20 ms, antes de normalizar. No corta por separado a cada hablante.
- Para pausas interiores de al menos 10 s, el informe `qc.pause_review` indica desde dónde escuchar hasta 15 s antes del silencio. En **Comparar**, el cambio permite escuchar el aviso previo. Esto no identifica palabras por sí solo.
- Si existe `transcript.json` junto a `audio_project.json`, **Acortar silencios** también busca avisos de incidente seguidos de un regreso explícito. Ejemplo: `{"segments":[{"start":12,"end":14,"text":"Pausa técnica"},{"start":48,"end":50,"text":"Regresamos"}]}`. Tiempos ordenados en segundos del montaje original, no del máster editado. La app no genera la transcripción ni la envía a un servicio.
- Solo se une el intervalo si hay al menos 5 s de silencio común dentro de esos límites que comiencen como máximo 30 s tras el aviso, y el regreso se produce en 240 s o menos. Conserva la frase de regreso. Solo se reconocen algunas fórmulas en español en segmentos de hasta 12 s. Cortes manuales y límites de palmada tienen prioridad. Comprueba los cortes **Pausa técnica**: la detección no garantiza que todo el intervalo sea descartable. El video no se recorta.
- Para ajustes editoriales usa `audio-folder-render --project "/ruta/revision" --cuts "/ruta/cortes.json"`. El contenido es, por ejemplo, `[[32.4,39.2],[60,66]]`. Los tiempos se cuentan en el montaje antes de cortar, desde cero, no desde el inicio de la grabación. Los intervalos manuales tienen prioridad sobre pausas coincidentes. No se guardan como ajustes por defecto para renders futuros.
- `render_report.json` guarda `qc.quiet_ranges`, `qc.cuts` (inicio, fin, posición resultante y motivo) y, si hay ediciones, `qc.edited_markers`. El reproductor usa los marcadores ajustados. Los JSON/CSV de análisis originales no se desplazan. Las versiones con cortes quedan en revisión y ya no coinciden con el vídeo continuo.

## Editar desde el reproductor

1. Elige la versión base en **Comparar**. Pulsa una hora de **Palmadas** para ir a la línea discontinua. Si se está comparando con una versión que conserva la señal, se selecciona esa versión. En un máster ya recortado solo se oye el empalme.
2. **+** y **−** amplían o reducen la zona del cabezal hasta 128×. Desplázate con el trackpad, Mayús y rueda o la barra bajo las ondas. **Ver todo** vuelve a 1×. Las curvas de LUFS y ganancia comparten el eje original. Guardar la sesión conserva la vista y las versiones, no una selección sin aplicar.
3. Pulsa **Recortar** y arrastra sobre una onda. También puedes usar **Inicio aquí** y **Fin aquí**, o escribir segundos, `mm:ss.ss` o `hh:mm:ss.ss`. Se usa el reloj **Original**, incluso con cortes anteriores. Elige quitar ese tramo o conservarlo y descartar ambos extremos. Comprueba la duración estimada.
4. **Crear versión** recorta el máster elegido y su referencia sin procesar, con fundidos de 20 ms. No recupera lo ya eliminado: para ello selecciona una versión anterior. Siempre parte del máster, aunque estés escuchando **Sin procesar**. Mide de nuevo LUFS integrados y pico real sin aplicar otra normalización. Revisa los avisos y escucha el resultado.
5. Se abre la nueva comparación. **Ver archivos** muestra la carpeta `render-*` dentro de la revisión, con `master.wav`, `before.wav` e informe que referencia la versión base. No se reescriben fuentes, pistas, video ni entregas en `bounce-auto`. Para retomar esas versiones usa **Sesiones**.

## Progreso y destino

La barra indica avance de la etapa, no una estimación ficticia de tiempo restante. Durante análisis muestra pistas completadas y durante mezcla el porcentaje procesado. La verificación y normalización se muestran como operaciones sin porcentaje. **Cancelar** interrumpe el grupo de procesos offline y conserva los renders anteriores. Un análisis interrumpido puede dejar informes parciales: vuelve a analizar. No detiene Logic ni interrumpe la entrega al proveedor de archivos.

La interfaz activa **Guardar también en bounce-auto** por defecto; en CLI hay que pedir `--project-bounce` en `audio-folder-render`, `audio-folder-batch` o `run`. El flujo offline entrega solo los WAV finales: con `--video`, uno para **Plataformas** y otro para **Video**. En el flujo de bounce nativo se entregan bounce y máster. La carpeta se crea al lado del paquete, nunca dentro de `.logicx`. Seleccionar `Audio Files` de un proyecto detectado usa su carpeta superior. Si un nombre existe se agrega un número. La carpeta se excluye al escanear y al clonar. Si falla la entrega verifica permisos, espacio y sincronización; el máster offline queda en la revisión.

## Comparar versiones

Abre hasta dos másteres. **Añadir referencia** fija una revisión continua sin cortes y con el mismo reloj original. Elige la carpeta de revisión con su informe y máster, no un WAV suelto. Pulsa **V** o la onda de referencia para escucharla. Los tiempos de **Palmadas** llevan a V un segundo antes del golpe cuando hay una referencia fijada. No se puede editar V ni sustituirla como versión principal. **Quitar referencia** solo la retira del reproductor. Guardar la sesión conserva la selección.

Con un máster y la referencia, **Diferencia** muestra video menos máster en LU. Con dos másteres compara el segundo menos el primero, sin incluir V. No se calcula la diferencia en cortes, silencios por debajo de −70 LUFS ni ventanas de tres segundos que cruzan un empalme. Las medidas se toman cada medio segundo en cada WAV y se sitúan en el reloj original.

**Control de clipping**. La app cuenta muestras individuales por canal en los extremos reales de cada formato PCM y comprueba el pico real medido por FFmpeg frente al perfil. El render offline registra `tracks[].source_pcm`, `qc.preview_pcm`, `qc.master_pcm` y, si corresponde, `video.master_pcm`. Si una toma ya llega al máximo se avisa; si la mezcla previa lo alcanza o el máster incumple la verificación se detiene la entrega. El recorte manual también verifica el WAV resultante. En Comparar se relee el archivo, incluso si es una versión anterior.

**Picos en las tomas**. Despliega este apartado debajo del reproductor. En renders nuevos se revisa el PCM de cada entrada, sin depender de Logic ni de una transcripción. Elige un punto para escuchar desde dos segundos antes. El pico local en dBFS es el máximo de muestra en una ventana de un segundo del máster, no el pico real del episodio. La duración indica el tramo más largo de muestras consecutivas al límite en el canal de origen. En coma flotante se pueden superar 0 dBFS sin que se haya truncado la señal.

- Los eventos agrupan muestras del mismo canal separadas por un máximo de 50 ms. Se aplica el inicio de la toma, su recorte y la lista de cortes antes de agrupar. El render guarda `qc.source_peaks` y `video.source_peaks` en los tiempos de cada WAV. Se conservan hasta 4096 tramos por archivo; si se supera ese límite se avisa y el contador total sigue siendo exacto.
- Para un bounce estéreo que no incluye las pistas aisladas en su revisión, abre una versión continua y las ediciones del mismo montaje. En **Comparar > Picos en las tomas > Contrastar con Logic** selecciona el proyecto. No se abre Logic ni se escribe en el paquete. Se buscan coincidencias con la referencia mediante correlación normalizada a 2 kHz en fragmentos de hasta dos segundos. Se descartan repeticiones ambiguas y golpes sin contexto suficiente. El punto estimado se traslada a cada edición según sus cortes. No identifica la toma activa de un comp ni demuestra que una pista esté abierta.
- **Sin ubicar** muestra los tiempos en los archivos originales, no en el máster. No uses esos tiempos como cortes. La referencia admite hasta tres horas; la búsqueda intenta hasta 64 eventos por ejecución. Los resultados se guardan en la biblioteca local, en `Sessions/PeakReviews`. Un cambio en tamaño o fecha del informe o WAV invalida su resultado. Si cambias de proyecto, tomas, referencia o edición, vuelve a contrastar.
- Escucha primero la toma, luego la mezcla y ambas entregas. Un pico breve de origen no justifica atenuar el máster ni reconstruir automáticamente una voz. Si hay un defecto audible, prueba un retoque localizado sobre una copia y vuelve a medir y comparar. Mantén el video en el reloj original.

Para automatizar el contraste desde un script, sin interfaz ni servicios externos:

```sh
daw-podcast-automation audit-sources --source "/ruta/Copia.logicx" \
  --review "/ruta/Plataformas" --review "/ruta/Referencia"
```

Devuelve JSON en el orden indicado. Cada carpeta debe contener un `render_report.json` de la revisión. El diagnóstico se recupera al volver a abrir las versiones en la app.

**Antes del limitador**. `qc.pre_limiter_peaks` lista los máximos por bloque de un segundo que llegan al umbral del primer limitador. El reproductor descarta los puntos en cortes, ordena los demás por amplitud y salta dos segundos antes del punto elegido. `qc.max_retained_block_peak` muestra el mayor máximo conservado incluso si no alcanza el umbral. Si un bloque cruza un corte y su máximo cae dentro, no se recalcula el parcial restante. `video.max_block_peak` incluye todo el montaje, también las palmadas. Un valor positivo antes del limitador no implica clipping en el archivo entregado. Un resultado sin muestras al máximo no descarta distorsión en la captura, compresión audible ni señales duplicadas en dos canales.

La gráfica mide los WAV completos con FFmpeg EBU R128, ventanas de 3 s cada 0,5 s. No hay dato antes de 3 s ni en el interior de los cortes. La referencia amarilla es el objetivo integrado, no la consigna de cada momento. El gris es el WAV sin procesar de la versión elegida. Pulsa para situarte; **Diferencia** muestra el segundo máster menos el primero (escala ±4 LU; lectura numérica sin recorte). Una diferencia entre mezclas con instrumentos distintos no aísla el efecto de nivelar la voz.

La fila inferior muestra solo la corrección dinámica del micrófono seleccionado, en el reloj original. No es la variación de LUFS del máster. Las revisiones antiguas usan sus rampas guardadas. Si ambos informes tienen letras distintas (campo `version` o nombre de entrega con ` - B - `, por ejemplo), se respetan las letras y se ordenan alfabéticamente; en otro caso se usa A/B.

1. **Abrir revisiones** admite dos carpetas de versiones y, opcionalmente, una tercera de referencia continua. En esta vista la raíz representa el primer máster si existe y cada `render-*` uno posterior. Las fuentes, su orden, los tiempos, los recortes de entrada y la duración original deben coincidir. Cuando no hay letras explícitas, inicialmente se coloca primero la versión con menos cortes. **Sustituir** cambia solo la seleccionada.
2. Cada onda muestra los picos del WAV final, leídos por bloques. El eje común es el montaje antes de cortar. Una franja amarilla marca tiempo eliminado; una línea discontinua señala el punto de referencia en la otra versión. Los números sobre la regla corresponden a la lista de cambios. Dentro de un corte, la versión editada apunta al empalme.
3. Pulsa una onda para situarte o usa las letras mostradas para cambiar de versión. Los números, las filas de cortes y los botones anterior/siguiente dejan tres segundos de contexto cuando es posible. El reloj superior y los marcadores usan tiempo del máster elegido. El reloj junto a la regla muestra el tiempo original.
4. Play o espacio inicia y pausa el WAV completo del modo seleccionado: **Máster** o **Sin procesar**. Ambos conservan la edición. El transporte local usa [AVAudioPlayer](https://developer.apple.com/documentation/avfaudio/avaudioplayer), sin enviar el archivo completo a la interfaz. Al cambiar de versión se retoma la posición equivalente, con una posible pausa breve. El volumen solo afecta a esta escucha, no al sistema ni al archivo. Al salir de la pestaña se detiene la reproducción. El atajo sigue activo con el foco en la regla o la barra de desplazamiento. Mover el cabezal mientras suena conserva la reproducción; si está en pausa, Play comienza en el punto elegido.
5. **Comparar 15 s a volumen similar** es otra escucha con ajuste RMS limitado para comparar el procesamiento. La reproducción completa no lleva esa compensación. No se reproduce al abrir el panel.

Desde desarrollo: `.venv/bin/python -m daw_podcast_automation.gui --review "/ruta/D" "/ruta/C"`. Para verificar el paquete local: `open -n "dist/dual/Logic Podcast Automation.app" --args --check-review "/ruta/D" "/ruta/C"`. Espera las ondas y los niveles, prueba la diferencia en LU, comprueba los tiempos de corte, prueba el transporte con volumen interno cero y carga fragmentos pausados. Busca `[check-review] OK` en `~/Library/Logs/Logic Podcast Automation/general.log` o el fallo en `errors.log`.

## Qué escuchar y entregar

- `before.wav`: suma con montaje y protección de picos. No es el bounce de Logic.
- `preview_mix.wav`: mezcla procesada antes de normalizar.
- `master.wav`: WAV de entrega tras revisar los avisos y escuchar. El perfil mono mide el canal mono directamente.
- `render_report.json`: filtros, ajustes, mediciones y QC. `passed` indica controles técnicos superados; `review` exige comprobar montaje por sellos de grabación, posibles muestras saturadas o tramos de nivel muy bajo. La detección no garantiza ausencia de distorsión.
- `stems/001.wav`, etc.: opcionales, un WAV float de 32 bits por archivo activo, todos con inicio cero y duración de episodio. Importa cada uno en una pista separada de Logic desde la misma posición a 48 kHz. No sumes también el máster. No contienen el limitador ni la normalización del bus final; el orden y los nombres están en el informe.
- `audio_project.json`, `audio-folder-config.json`, `track-reports/`, `timeline_events.json` y `.csv`, `review_markers.json` y `REVIEW_TIMELINE.md`: montaje, ajustes y navegación. Las fuentes permanecen en la ruta original.

Elige un marcador o mueve el cursor. Los fragmentos duran hasta 15 s con ajuste RMS limitado para facilitar la comparación; no modifican los archivos. Revisa entradas de cada voz, consonantes, respiraciones, música, voces simultáneas, cortes entre tomas y final. Escucha también el WAV completo al nivel real. Si la música o el ruido suben de forma extraña, revisa los roles o compara sin procesamiento.

## Varios episodios

En **Procesar varios episodios**, agrega una carpeta independiente por episodio y selecciona perfil y exportación. Para respetar los ajustes de la tabla agrega la revisión ya analizada, no la carpeta cruda. Si se agrega una carpeta cruda, el lote busca `audio-folder-config.json` en ella y, en su ausencia, detecta los archivos. Las revisiones existentes reciben el render en su propia carpeta. Los proyectos nuevos y el resumen van a la raíz de salida.

```bash
.venv/bin/daw-podcast-automation audio-folder-batch --source "/ruta/uno" --source "/ruta/dos" --profile podcast-stereo --output-root "$HOME/Desktop/LPA"
```

`--stems` añade pistas; `--no-processing` desactiva el procesamiento de voces. El lote avanza en serie, actualiza `batch_report-*.json` después de cada episodio y devuelve código 1 si alguno falló. Repite solo los fallidos. Los estados de revisión no cuentan como errores. Una hora estéreo ocupa aproximadamente 3,1 GB para los tres WAV y 1,38 GB adicionales por pista exportada, además de fuentes e informes.

El lote no busca palmadas, no adjunta el instrumento individual ni reutiliza cortes manuales de renders anteriores. Para conservar límites confirmados usa revisiones analizadas. Valida primero un episodio de cada configuración. Reserva aproximadamente 1 GB adicional por hora para cada WAV estéreo de video y lo mismo para cada copia de entrega, además del espacio temporal.

## Automatización local

Un asistente o script con permiso para ejecutar procesos locales puede usar la misma CLI sin simular clics. Ejemplo de inspección de solo lectura sobre el material:

```bash
"dist/dual/Logic Podcast Automation.app/Contents/MacOS/Logic Podcast Automation" --cli inspect-episode --source "/ruta/episodio" --sync-marks
```

En caso de éxito, stdout es JSON (`schema_version: 1`) con pistas, tiempos y avisos. `--config` admite una selección previa. Sin `--sync-marks` no se buscan palmadas; con la opción, `sync_candidates` usa segundos de grabación y admite valores nulos. Los registros locales pueden contener rutas. La inspección no autoriza a descartar canales ni a cortar.

Para producir, usa `audio-folder-project` seguido de `audio-folder-render` o `audio-folder-batch`. Comprueba código de salida, `render_report.json`, advertencias de QC y entregas antes de continuar: un estado de revisión no es un fallo del proceso. No hay servidor MCP ni control remoto universal de la ventana.

## Verificación reproducible

```bash
.venv/bin/python -m unittest discover -s tests -v
node --test tests/review_ui.test.cjs
.venv/bin/python scripts/compare_timing.py "/ruta/referencia.wav" "/ruta/master.wav"
```

El comparador necesita 20 segundos como mínimo. Busca el desfase en cuatro ventanas por correlación, con umbral 0,3 y desfase absoluto inferior a 10 ms. Un valor negativo indica que el segundo archivo se adelanta. Fallar la prueba no autoriza a mover automáticamente todo el montaje. Contrasta los cortes con un WAV de referencia y descarta silencios, cambios de edición y retardos de codificación. La medición por ventanas no verifica cada segundo del episodio.
