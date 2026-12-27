# 0009. Buscar por significado con Ollama y pgvector, sin índice

- Estado: aceptada
- Fecha: 2026-12-28

## Contexto

La búsqueda por palabras no encuentra «no llega el presupuesto» si se pregunta por «problemas de dinero». Hace falta
comparar significados, en local y sin añadir otro servicio.

## Decisión

- Los vectores los calcula **Ollama**, que ya está instalado, con `embeddinggemma`: multilingüe y pequeño. Se cambia con
  `MT_EMBEDDING_MODEL` y se desactiva dejándolo vacío.
- Se guardan trozos de unos 500 caracteres, no frases sueltas: «sí, el jueves» no dice de qué se habla.
- **Sin índice ni medida fija** en la tabla `passages`. Compararlos todos es exacto y permite cambiar de modelo sin
  migración. Con 40.000 trozos de 768 números, la consulta tarda 0,2 s.
- El worker prepara una reunión cuando no tiene resúmenes que hacer: las nuevas, las que se corrigen, las anteriores a
  esta función y todas si cambia el modelo.
- Es **otro modo de buscar**, no una mezcla: por palabras se sabe que algo no se dijo; por significado siempre sale lo
  más parecido, aunque se parezca poco.

## Alternativas descartadas

- **Índice HNSW**: solo compensa con muchos más trozos, y obliga a fijar la medida del vector.
- **sentence-transformers en el worker**: añade PyTorch, varios GB.

## Consecuencias

Si falta el modelo, lo demás funciona igual y la web dice qué descargar. `passages` se puede borrar y rehacer. La calidad
de los resultados está sin probar con reuniones reales: los tests usan vectores de mentira.
