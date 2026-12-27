# 0008. Distinguir quién habla en local, trozo a trozo

- Estado: aceptada
- Fecha: 2026-12-28

## Contexto

Todo lo que suena en el ordenador aparecía como «Otros», aunque hablaran cinco personas. El plan era usar pyannote
community-1, que exige una cuenta de Hugging Face y PyTorch (varios GB).

## Decisión

- **sherpa-onnx** con dos modelos abiertos (33 MB entre los dos): los turnos de pyannote segmentation 3.0 (MIT) y las
  huellas de voz de WeSpeaker (CC-BY 4.0). Se descargan con `make models`, sin cuenta, y se comprueba su SHA-256.
- Se hace **con cada trozo**, antes de borrar su audio, así que también funciona en directo. `domain/speakers.py` compara
  la huella de cada voz con las ya oídas en la reunión.
- El micrófono siempre es «Yo». A las demás voces les pone nombre una persona.
- **Las huellas de voz son datos biométricos**: no salen del ordenador, no se comparan entre reuniones, y se borran en
  cuanto la reunión termina de transcribirse.

## Alternativas descartadas

- **pyannote community-1**: más preciso, pero con cuenta, permiso y una imagen de Docker varias veces mayor.
- **Separar las voces al final, con todo el audio**: habría que guardar el audio, y ahora se borra al transcribir.

## Consecuencias

En una prueba con cuatro personas (una grabación pública en chino) reconoció a las cuatro en trozos de 20 s. En trozos de
12 s, los del asistente en vivo, creó una persona de más: basta con ponerles el mismo nombre. Falta probarlo con reuniones
reales en español. Si esto falla o faltan los modelos, la transcripción sale igual. Se desactiva con `MT_SPEAKERS=false`.
