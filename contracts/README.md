# Contratos

El contrato OpenAPI de cada módulo. Los módulos solo se hablan por estas API, y la web saca de aquí sus tipos.

- Los genera el código de cada API: tras cambiarla, `make contracts` y se suben junto al cambio.
- `make gate` falla si no están al día, así que en cada PR se ve qué cambia para quien usa la API.
- Al cambiar algo que ya se usa: añadir campos opcionales o rutas nuevas es seguro; quitar o renombrar obliga a
  cambiar a la vez a quien lo usa (la web, el agente de captura y los otros módulos).
- Los errores del módulo `transcriber` son `application/problem+json`, con el motivo en `detail`.
