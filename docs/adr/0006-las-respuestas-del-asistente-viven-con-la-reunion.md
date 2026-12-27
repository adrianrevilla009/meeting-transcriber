# 0006. Las respuestas del asistente viven con la reunión, en el módulo 1

- Estado: aceptada
- Fecha: 2026-12-28

## Contexto

El asistente guardaba preguntas y respuestas solo en memoria: al reiniciarlo desaparecían, y no salían en el Markdown de
la reunión.

## Decisión

El asistente guarda cada pregunta y su respuesta en el transcriber (`PUT /meetings/{id}/questions/{key}`) y las recupera al
volver. Sigue sin base de datos propia. Los identificadores de sus eventos crecen entre reinicios, así que la web reconecta
sin perder ni repetir nada, y le pide que siga escuchando si lo estaba.

## Alternativas descartadas

- **Una base de datos del asistente**: borrar una reunión tendría que borrar en dos sitios, y podría quedar un rastro.
- **Que el asistente escriba en la base de datos del transcriber**: los módulos solo se hablan por HTTP.

## Consecuencias

Las preguntas se borran y se exportan con su reunión. Si el transcriber no responde, el asistente sigue funcionando y
reintenta guardar durante unos segundos; pasado ese tiempo, esa pregunta solo queda en memoria.
