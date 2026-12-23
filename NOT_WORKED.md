# What Did Not Work

Este archivo registra intentos fragiles, fallos reales y decisiones que conviene no repetir sin cambiar el enfoque.

## Sincronía

- Abrir dos carpetas de revisión no prueba la recuperación de una sesión. El video fijado como referencia ocultaba **Diferencia** aunque solo había otro máster. Probar también el estado guardado y excluir de la diferencia las ventanas que atraviesan cortes.
- Al abrir una compilación nueva desde Finder, macOS puede pedir de nuevo acceso a discos externos. No confundir una lectura pendiente con un archivo perdido ni lanzar lecturas duplicadas.

- Una correlación alta sobre un único transitorio ubicó una palmada en la toma equivocada. Comparar también el contexto y la segunda mejor posición; si hay dudas, conservar el tiempo de origen sin proponer un salto.

- El detector de transitorios no encontró en un máster limitado dos palmadas que sí se oían y se detectaban en las fuentes. No deducir ausencia de palmadas de una detección vacía ni cortar automáticamente ante cualquier golpe.

## Logic UI scripting

- Escribir mientras Logic importa puede cerrar el selector, activar transporte o cambiar la ruta. Verificar documento, foco, selección y transporte antes de guardar. No marcar una entrega como verificada solo porque existe el archivo.

- Una salida 3-4 deshabilitada produjo un WAV temporal sin señal que Logic retiró al terminar. No dar por válida una exportación por el tamaño del archivo mientras se genera ni sustituir el instrumento por otro sintetizador.

- El bounce via UI scripting sigue siendo la parte mas fragil del proyecto.
- `keystroke` en AppleScript dispara bloqueos de macOS si no hay permisos exactos de Accessibility/Input Monitoring.
- `Automation` no siempre muestra la app o Python, porque el launcher abre un proceso por detras.
- El dialogo `Go To Position` de Logic no expone un text field simple; usarlo para ubicar markers por tiempo no quedo resuelto.
- La automatizacion del cuadro de bounce depende demasiado de la UI real del equipo y del idioma de Logic.

## Deteccion de voces

- Detectar voces por nombre de archivo no alcanza en sesiones reales.
- Archivos con nombres como `Untitled 1_1#02.aif` no dan pistas utiles.
- Un mismo mic puede contener speech, musica, ruido o pausas, asi que no conviene etiquetar todo el archivo como voz.
- La ganancia base por archivo puede ayudar, pero no resuelve cambios de nivel dentro de una misma track.

## Plugins

- Todavia no hay insercion/configuracion automatica de plugins stock de Logic.
- Intentar que el sistema "suene bien" solo por LUFS seria insuficiente.
- El orden correcto no es solo normalizar; hace falta limpieza, EQ, dinamica, control de picos y master final.
- El procesado offline aplica una cadena fija cuando se indica Voz. No elige EQ correctivo por micrófono ni inserta plugins dentro de Logic.

## Sincronía

- En una prueba real hubo 24 ms constantes de adelanto respecto al MP3 de referencia, por encima de la tolerancia de 10 ms. No se observó deriva en las cuatro ventanas. Falta comparar con PCM de la misma sesión antes de atribuir la causa o desplazar las pistas.
- Los sellos de grabación no recuperan cortes editoriales posteriores. Una revisión antigua sin tiempos de montaje no se convierte automáticamente.

## Essentia

- `pip install essentia` fallo en este Mac por build nativo y dependencias de toolchain.
- Essentia no debe ser dependencia critica del MVP hasta tener instalacion estable.
- Puede seguir como research para `envelope`, `EBU short-term` y QC, pero el backend principal debe seguir siendo `librosa + ffmpeg` por ahora.

## Fuentes y assets

- Proyectos en Google Drive pueden fallar si los assets no estan descargados localmente.
- `Operation not permitted` al clonar desde `CloudStorage` suele indicar que Google Drive/iCloud no descargo el proyecto completo o que macOS bloqueo permisos de lectura.
- Algunos proyectos de Logic son `project folder` y guardan `Audio Files` fuera del `.logicx`.
- Copiar solo el `.logicx` no alcanza cuando el proyecto depende de assets externos.

## UX

- El selector A/B anterior podía dejar solo la ruta visible. No se aisló la causa. La vista dedicada y la prueba en distribución ya cargan dos revisiones largas. No atribuir el fallo a permisos sin confirmación.
- Tener Logic abierto sin ventana de proyecto no permite comprobar M/S. No interpretar una lista vacía como ausencia de muteos.
- Si no hay ventana principal, enfocada ni accesible por AXWindows o AXChildren, no usar la imagen guardada como lectura en vivo. Puede corresponder a otra alternativa y no incluir todas las cabeceras.

- El launcher que abria Terminal era util para depurar, pero no es una buena experiencia final.
- La app necesita preflight de permisos antes de correr el bounce.
- La app necesita estados mas claros para diferenciar "corriendo", "esperando Logic", "fallo de permisos" y "fallo de audio".
