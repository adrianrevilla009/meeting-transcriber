# 0001. Tres módulos por HTTP y Docker Compose, no microservicios en Kubernetes

- Estado: aceptada
- Fecha: 2026-12-27

## Contexto

El proyecto toma como referencia de método a otro del mismo autor, Vivara: una plataforma multiempresa con Kafka,
Kubernetes y una docena de servicios. Esta herramienta la usa una persona, en su ordenador, sin nube.

## Decisión

Se copia **la forma de trabajar** (decisiones escritas, un único control de calidad, contratos primero, versiones
fijadas, estado en el repositorio), no la infraestructura. Se mantienen los tres módulos Python hexagonales, PostgreSQL y
Docker Compose. Los módulos se separan por lo que cada uno puede ver: solo `privacy-shield` sale a Internet.

## Alternativas descartadas

- **Kafka u otra cola**: una tabla de PostgreSQL basta para un par de trabajos a la vez, y no hay que mantener otro
  servicio (ver [0003](0003-trabajos-con-arriendo-en-postgresql.md)).
- **Kubernetes**: exige memoria que necesitan Whisper y el LLM.
- **Pasar a Kotlin**: los modelos de voz y de lenguaje se usan desde Python.
- **Un solo proceso**: perderíamos el aislamiento de red, que es lo que garantiza la privacidad.

## Consecuencias

Arranca con una orden en un portátil de 16 GB. A cambio no escala a muchas empresas a la vez; si eso hiciera falta, se
empezaría por separar los datos por cliente, no por cambiar de infraestructura.
