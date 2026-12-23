# TODO

## Prioridad alta

- MIDI: revisar instrumentos antes de exportar, señalar pilas cerradas y comprobar el desfase entre notas y ataques de audio en dos puntos. Probar otras localizaciones de Logic.

- Evaluar transcripción local en español y preescucha de las propuestas de corte antes del render. Medir falsos positivos cuando se habla de producción o se toca música en directo.
- Validar un de-esser acotado con impulsos y voces de distintos niveles antes de volver a incluirlo en los filtros automáticos.

- Añadir revinculación de medios movidos y detección de cambios sin guardar al cerrar. Automatizar la comparación de las dos entregas de un mismo render en el reloj de video.
- Validar las marcas AIFF de tomas consecutivas con relleno irregular y exigir confirmación al reconstruir una pausa de grabación. No inferir el reloj de la cámara a partir del montaje.

- Cerrar la validación de escucha y sincronía de [IN_PROGRESS.md](IN_PROGRESS.md).
- Estudiar coincidencias con retardo y desfase de reloj. No alinear ni silenciar canales sin confirmar la intención de la mezcla.
- Medir aparte las frases sin acompañamiento y la voz sobre música. Probar palmadas repetidas, percusión y ausencia de referencias en más configuraciones.
- Evaluar cortes e instrumentos por episodio en lote y salida JSON estructurada de producción para integraciones locales.
- Añadir reanudación de lotes y limpieza de revisiones incompletas tras una cancelación.
- Comparar niveles entre locutores, detectar filtración entre micrófonos, zumbido y ruido sostenido. Calibrar VAD con diálogo, música y risas.
- Incorporar comparación temporal con WAV de referencia en la ventana y avisos localizados de cortes.
- Probar gran cantidad de archivos cortos, medios externos, conexiones interrumpidas y carpeta sin espacio suficiente.

## Logic

- Antes de automatizar cambios de formato, capturar y restaurar el estado inicial del panel de bounce, verificar al reabrir y probar también los caminos de error y cancelación. Hoy el contraste de picos no abre el panel.
- Evaluar coincidencias de música sobre voces y señales estéreo en contrafase. No corregir automáticamente eventos sin identificación fiable.

- Validar varios instrumentos exportados, retornos auxiliares y detección de contenido duplicado en pistas de línea. La interfaz actual admite una exportación adicional por episodio.

- Distinguir muteo de pista, región, Solo y enrutamiento mediante una fuente verificable. Los metadatos de medios no resuelven esas decisiones.

- Verificar copias de paquetes y carpetas reales con recursos externos consolidados. Añadir comprobación previa del bounce y salida manual si cambia el diálogo.
- Validar el posicionamiento exacto de marcadores y la traducción de puntos de volumen en una copia. No activar escritura masiva sin verificar lectura de retorno.
- Evaluar plantillas de channel strip para plugins stock, buses por locutor y exportación de una pista por canal en lugar de una por archivo.

## Distribución y pruebas

- Probar el paquete sin entorno de desarrollo en otro Mac, revisar dependencias y licencias, firma de distribución y notarización.
- Ampliar pruebas de permisos, detección de proyectos, configuración de edición y rendimiento de sesiones largas.
- Valorar Essentia solo si mejora mediciones o diagnóstico de forma reproducible. Mantener el backend actual como ruta principal.
