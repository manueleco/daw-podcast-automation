# Audio Strategy

Este documento reevalua la logica de audio del proyecto. El objetivo no es solo lograr un bounce, sino que el resultado sea consistente, revisable y razonablemente listo para Spotify, Apple Podcasts, YouTube o plataformas similares.

## Principio central

No conviene prometer que cualquier audio quedara perfecto de forma automatica. Si conviene construir un pipeline que deje un podcast en un estado publicable y que marque problemas cuando el audio fuente necesita revision humana.

La meta realista del MVP es:

- nivelar speech de forma consistente
- evitar picos y distorsion
- limpiar problemas comunes sin destruir el audio
- cerrar loudness final por plataforma
- generar reportes y marcadores para revisar rapido en Logic

## Pipeline recomendado

1. `Ingest`

- Recibir proyecto Logic, folder de proyecto o carpeta de audios.
- Verificar que todos los assets existan localmente.
- Identificar canales, duracion, sample rate, bit depth, clipping y silencios.
- Crear copia de trabajo antes de cualquier cambio.

2. `Analyze`

- Medir `RMS`, `momentary loudness`, `short-term loudness`, `integrated LUFS`, `true peak` y rango dinamico.
- Clasificar ventanas como `speech`, `music`, `noise`, `silence` u `other`.
- Detectar segmentos problematicos: muy bajo, muy alto, clipping, ruido sostenido, hum o silencios largos.
- Guardar todo en JSON para que el flujo sea auditable.

3. `Prepare Mix`

- Aplicar gain staging por track o archivo, con limites conservadores.
- Generar automation draft por segmentos, no una sola ganancia para todo el archivo.
- Crear markers para `Dialogo`, `Musica`, `Ruido`, `Revision` y cambios grandes de nivel.
- Mantener los cambios reversibles cuando sea posible.

4. `Process`

- Para speech: high-pass, EQ correctivo suave, de-esser si hace falta, compresion, leveling y limiter ligero.
- Para musica: control de nivel, EQ minimo y ducking si compite con speech.
- Para ruido: no aplicar reduccion agresiva por defecto; marcar para revision si la confianza no es alta.
- Para master: EQ final minimo, compresion suave, limiter true peak y loudness metering.

5. `Bounce`

- Generar bounce desde Logic o desde un render offline si estamos trabajando con audios sueltos.
- Verificar que el archivo exista, tenga duracion esperada y no este vacio.

6. `Final Master`

- Medir `integrated LUFS` y `true peak`.
- Corregir a target final.
- Re-medir el master corregido.
- Exportar reporte final con before/after.

## Targets practicos

- Podcast stereo: `-16 LUFS integrated`, `<= -1 dBTP`, `48 kHz`.
- Podcast mono: `-19 LUFS integrated`, `<= -1 dBTP`, `48 kHz`.
- Si el audio se usara tambien para video/YouTube, mantener `48 kHz` y no perseguir volumen extremo.

## Decision sobre tracks vs master

El master decide si el episodio cumple el loudness final. Los tracks deciden si el contenido se escucha parejo antes de llegar al master.

Por eso:

- `integrated LUFS` se usa para entrega final.
- `short-term LUFS` y `RMS` se usan para nivelado local.
- automation por fragmentos se aplica sobre speech o music segun clasificacion.
- el sistema no debe subir silencios, respiraciones o ruido solo porque estan bajos.

## Dos modos de trabajo

## Modo A: proyecto Logic existente

- Clonar proyecto.
- Analizar assets de audio.
- Generar JSON de segmentos, markers y automation draft.
- Importar o aplicar cambios en Logic cuando la automatizacion sea confiable.
- Bouncear desde Logic.
- Medir y masterizar salida final.

Este modo respeta sesiones ya armadas, pero depende mas de UI scripting.

## Modo B: carpeta de audios configurada

- Recibir audios por canal con un archivo de configuracion.
- Procesar cada canal offline con una cadena controlada.
- Mezclar con reglas de buses.
- Exportar WAV final sin depender de Logic.
- Opcionalmente crear un proyecto Logic de revision.

Este modo puede ser mas estable para automatizacion real, porque evita la UI de Logic.

## Recomendacion senior

Para que esto sea funcional de verdad, conviene construir primero un motor offline confiable para audios sueltos y usar Logic como entorno de revision/bounce cuando sea necesario.

La ruta mas solida seria:

- mantener `Logic project mode` para proyectos existentes
- crear `audio folder mode` para automatizacion mas estable
- usar el mismo analisis JSON en ambos modos
- dejar que Logic reciba markers/automation cuando sea posible, pero no depender de eso para masterizar

## Plugin strategy

Para plugins stock de Logic, empezar con cadenas fijas y parametrizadas:

- `Speech Clean`: Channel EQ, DeEsser, Compressor, Limiter.
- `Speech Warm`: Channel EQ, Compressor, DeEsser, Limiter.
- `Music Bed`: Channel EQ, Compressor, Gain/Ducking.
- `Master Podcast`: Loudness Meter, Multipressor opcional, Adaptive Limiter.

La app no debe elegir plugins solo por LUFS. Debe elegirlos por rol de contenido, ruido, picos, sibilancia, rango dinamico y relacion speech/music.

## Guardrails

- No subir mas de `+6 dB` por segmento sin marcar revision.
- No bajar mas de `-6 dB` por segmento sin suavizado.
- No aplicar reduccion de ruido agresiva sin confianza alta.
- No tocar audio clasificado como `silence` salvo para fades o limpieza.
- No cerrar un master si `true peak` queda por encima del target.
- No marcar como listo si hay clipping severo, assets faltantes o duracion inesperada.

## Implementación actual

La estrategia anterior describe la meta. [Producción offline](docs/offline.md) documenta el comportamiento implementado y los criterios de aceptación.

- El render usa AIFF/BWF o posiciones manuales, no la base interna de edición de Logic.
- La clasificación emite speech, music u other. Los perfiles de pista se pueden corregir antes de analizar. La detección automática no garantiza separación de fuentes.
- El mix aplica ajustes por segmento de voz y usa la música como fondo solo cuando el rol corresponde. La cadena de voz dedicada utiliza FFmpeg, no plugins del DAW.
- El cierre se mide sobre el WAV de salida. El estado técnico no garantiza una buena edición ni sustituye la escucha del programa.
- Para certificar sincronía falta contrastar los resultados con una referencia PCM del mismo rango y validar los cambios de equipo.
