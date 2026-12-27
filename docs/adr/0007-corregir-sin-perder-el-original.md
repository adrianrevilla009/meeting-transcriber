# 0007. Corregir la transcripción sin perder el original, y nada extraído sin cita

- Estado: aceptada
- Fecha: 2026-12-28

## Contexto

Whisper se equivoca con nombres y palabras propias, y hasta ahora no se podía arreglar. Además, el resumen es texto libre:
no se podía comprobar de dónde salía una tarea o una fecha.

## Decisión

- **Correcciones**: `segments.text` es lo que se enseña, se busca, se resume y se exporta. La primera vez que alguien
  corrige una frase, lo que escribió Whisper pasa a `segments.original_text`, y ya no cambia. Se puede recuperar siempre.
  Solo corrige una persona: el LLM nunca escribe en la transcripción.
- **Tareas, decisiones y fechas**: el LLM las propone con una cita, y `domain/items.py` busca esa cita palabra por palabra
  en la transcripción. Si no está, el punto se descarta. El responsable y el plazo también tienen que haberse dicho.

## Alternativas descartadas

- **Guardar las correcciones aparte y mezclarlas al leer**: cada lectura y el índice de búsqueda tendrían que mezclarlas.
- **Enseñar los puntos sin cita con un aviso**: un dato inventado con aviso sigue siendo un dato inventado.

## Consecuencias

Un modelo que parafrasea las citas perderá puntos ciertos: se prefiere eso a enseñar uno falso. Analizar una reunión hace
una llamada más al LLM por cada parte. Al analizar otra vez, las tareas marcadas como hechas siguen hechas.
