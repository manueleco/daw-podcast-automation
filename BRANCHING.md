# Branching

## Ramas

- `main`: rama estable y publica.
- `dev`: rama de integracion para trabajo activo.
- `feature/<nombre>`: cambios grandes o experimentales antes de integrarlos a `dev`.

## Flujo recomendado

- Trabajar cambios diarios en `dev`.
- Crear `feature/<nombre>` si el cambio puede tardar o romper el flujo.
- Integrar a `main` solo cuando el CLI compile y el estado publico del repo este limpio.
- Evitar subir logs, bundles `.app`, `.venv`, `.internal` o outputs de audio.

## Commits

- Usar commits pequenos cuando el cambio sea claro.
- Usar un commit agrupado cuando el cambio sea una reorganizacion de docs o roadmap.
- Antes de push, revisar `git status --short` y buscar data sensible si hubo rutas locales o logs.
