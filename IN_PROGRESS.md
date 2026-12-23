# In Progress

## Validación de entrega

- Se contrastaron picos de origen con una mezcla nativa de tres voces, tomas compuestas e instrumentos virtuales. Falta validar los casos ambiguos de música superpuesta y comping. No asumir que una pista sin mute tiene señal.
- Comprobar las pausas de interpretación y las reanudaciones técnicas contra el video y una escucha completa antes de publicar.

- Probar en una copia M y S encendidos por separado, pistas ocultas, muteos por región y cambio de alternativa. Distinguir audio de instrumentos MIDI antes de comparar con un bounce nativo.
- C/D, mismo piano y cortes: la dispersión P90 menos P10 de LUFS de corto plazo en la mezcla durante diálogo estimado bajó de 5,2 a 4,6 LU con nivelación por segmentos. Falta escuchar el episodio completo y distinguir diálogo sin acompañamiento de voz sobre música.
- En las dos referencias de sincronía se midieron 0 ms de desfase entre tomas y WAV continuo. Aún falta contrastar el principio y final con la imagen.

- Escuchar el primer episodio completo: cambios de toma, equilibrio entre voces, música, pausas, respiraciones y cierre.
- El WAV cumple LUFS, pico y duración. El montaje reconstruido conserva el estado `review`: comparar con un bounce PCM del mismo rango antes de dar por resuelta la sincronía.
- Se probó otra sesión real con cuatro canales, pausas, música y dos ediciones. Pendiente: validar más de una hora y hasta diez canales, y contrastar el montaje con vídeo.
- Abrir una sesión nueva de Logic e importar todas las pistas exportadas desde cero. Comparar cortes y ganancia con la mezcla previa, sin duplicar la suma con el máster.

## Criterio para pasar a lotes reales

Procesar primero un episodio de cada configuración de grabación. Si cambia el montaje o la detección de voz modifica música, ajustar la selección y los roles y volver a analizar. No procesar la temporada completa sin validar estas muestras.
