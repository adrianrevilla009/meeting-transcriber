# 0004. El audio espera en el navegador hasta que el servidor lo confirma

- Estado: aceptada
- Fecha: 2026-12-27

## Contexto

La grabadora web guardaba en memoria lo que aún no había subido. Tras cinco intentos fallidos, o al cerrar la pestaña, ese
audio se perdía, y una reunión no se puede repetir.

## Decisión

- Cada trozo se escribe en IndexedDB **antes** de enviarlo y se borra cuando el servidor lo confirma.
- Se reintenta sin límite, cada vez con más espera, y enseguida al volver la red. Solo se descarta lo que el servidor
  rechaza de forma definitiva (por ejemplo, una reunión borrada).
- Del trozo en curso se guarda un borrador cada 5 segundos.
- Al abrir la web se envía lo que quedara de otra vez. Un Web Lock evita que dos pestañas envíen lo mismo.

## Alternativas descartadas

- **Service Worker con sincronización en segundo plano**: Firefox y Safari no la tienen.
- **Transmitir el audio por WebSocket**: un corte sigue perdiendo lo que iba en camino, y hay que guardarlo igual.

## Consecuencias

El audio pendiente queda en el disco del navegador hasta que se envía, sin cifrar por la aplicación; se borra después.
Un cierre brusco puede perder como mucho los últimos 5 segundos.
