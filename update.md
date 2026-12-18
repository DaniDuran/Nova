Las cuatro decisiones cambian el sistema de una manera importante: ya no será un sorteo ocasional, sino una aplicación de **ciclos periódicos de asignación, con intervención y aprobación humana, excepciones parametrizables y operación local en un solo equipo**.

Voy a conservar los requisitos que ya habíamos definido: Python, SQLite, Windows 10/11, bajo consumo de recursos, datos personales mínimos, compatibilidad entre vehículos y parqueaderos, máximo un cupo por unidad como regla general y trazabilidad de cada sorteo.

## **1. Decisiones funcionales que quedan establecidas**

| Aspecto     | Decisión      | Cómo se implementará                                |
| ----------- | ------------- | --------------------------------------------------- |
| Modalidad   | Periódico     | Ciclos recurrentes configurables                    |
| Mecanismo   | Supervisado   | Simular, revisar, aprobar y ejecutar                |
| Excepciones | Configurables | Parámetros, vigencias, condiciones y autorizaciones |
| Equipos     | Individual    | Base SQLite local en un solo computador             |

### **Flujo de cada período**

1. **Preparar el período**

   El administrador configura las fechas, abre el ciclo y establece el cierre de inscripciones.
2. **Validar información**

   Se revisan unidades, vehículos, parqueaderos disponibles, compatibilidades y excepciones vigentes.
3. **Simular el sorteo**

   El sistema calcula las posibles asignaciones sin modificar las asignaciones definitivas.
4. **Supervisar resultados**

   El responsable revisa los resultados, conflictos, unidades no asignadas y excepciones aplicadas.
5. **Aprobar y ejecutar**

   Solo después de la aprobación explícita se guardan las asignaciones definitivas en una transacción.
6. **Cerrar y conservar historial**

   Se genera el informe del período y se conserva el resultado para auditoría y futuras consultas.

**Regla importante:** ser periódico no significa que el sistema deba ejecutar sorteos automáticamente. Los ciclos se repiten según el calendario configurado, pero la ejecución definitiva requiere supervisión y autorización.

## **2. Arquitectura técnica ajustada**

La arquitectura seguirá siendo sencilla para que funcione bien en un computador corporativo sin depender de Internet ni de un servidor externo.

**Interfaz de escritorio**

Python + CustomTkinter

**Módulos de gestión**

Unidades, vehículos, parqueaderos y períodos

**Módulos de control**

Reglas, excepciones, supervisión y auditoría

**Capa de servicios y lógica de negocio**

Motor de sorteo · Validaciones · Aprobaciones · Reportes

**SQLite local**

Datos, ciclos, asignaciones, historial y auditoría

### **Estructura de carpetas actualizada**

```
sistema_parqueaderos/
│
├── main.py
├── config/
│   ├── settings.py
│   └── reglas_default.py
│
├── database/
│   ├── connection.py
│   ├── schema.sql
│   └── migrations/
│
├── models/
│   ├── unidad.py
│   ├── vehiculo.py
│   ├── parqueadero.py
│   ├── ciclo.py
│   ├── sorteo.py
│   ├── asignacion.py
│   ├── regla.py
│   └── excepcion.py
│
├── repositories/
│   ├── unidad_repository.py
│   ├── vehiculo_repository.py
│   ├── parqueadero_repository.py
│   ├── sorteo_repository.py
│   └── reglas_repository.py
│
├── services/
│   ├── ciclo_service.py
│   ├── validacion_service.py
│   ├── sorteo_service.py
│   ├── excepciones_service.py
│   ├── aprobacion_service.py
│   ├── asignacion_service.py
│   ├── auditoria_service.py
│   └── backup_service.py
│
├── views/
│   ├── dashboard.py
│   ├── unidades_view.py
│   ├── vehiculos_view.py
│   ├── parqueaderos_view.py
│   ├── ciclos_view.py
│   ├── sorteo_view.py
│   ├── excepciones_view.py
│   └── reportes_view.py
│
├── controllers/
├── reports/
├── assets/
├── backups/
└── tests/
```

**Ajuste por operación individual:** no se necesita una arquitectura cliente-servidor, sincronización entre equipos, API remota ni base de datos compartida. La aplicación trabajará sobre una base SQLite local. La base de datos se almacenará fuera de la carpeta temporal o interna del ejecutable para evitar perderla al actualizar el programa.

## **3. Modelo de datos SQLite actualizado**

La principal modificación consiste en incorporar el concepto de **ciclo periódico**, separar la simulación de la ejecución definitiva y registrar la aprobación humana.

### **Tablas principales**

| Tabla                    | Función                                             |
| ------------------------ | --------------------------------------------------- |
| `torres`                 | Catálogo de torres                                  |
| `unidades_residenciales` | Torre y número de apartamento                       |
| `vehiculos`              | Tipo, placa o identificador único                   |
| `parqueaderos`           | Inventario, dimensiones, ubicación, uso y estado    |
| `compatibilidades`       | Tipos de vehículo permitidos en cada espacio        |
| `configuracion_periodos` | Frecuencia y parámetros de los ciclos               |
| `ciclos_sorteo`          | Cada período de asignación                          |
| `reglas_asignacion`      | Reglas generales y límites de cupos                 |
| `reglas_excepcion`       | Tipos y condiciones de excepciones permitidas       |
| `excepciones_unidad`     | Excepciones autorizadas para unidades concretas     |
| `sorteos`                | Ejecuciones y simulaciones dentro de un ciclo       |
| `resultados_simulacion`  | Resultados provisionales                            |
| `aprobaciones`           | Revisión y autorización de resultados               |
| `asignaciones`           | Asignaciones definitivas                            |
| `usuarios`               | Usuarios y roles locales                            |
| `auditoria`              | Registro de cambios y operaciones                   |
| `historial_estados`      | Cambios de estado de unidades, vehículos y espacios |

### **Nuevas tablas fundamentales**

**A.&#x20;**`configuracion_periodos`

Permite cambiar la frecuencia sin modificar el código.

Campos sugeridos:

- `id_configuracion`
- `nombre`
- `frecuencia`: mensual, trimestral, semestral, anual o personalizada.
- `duracion_periodo`
- `dias_inscripcion`
- `dias_revision`
- `fecha_proximo_ciclo`
- `activa`

La frecuencia y las fechas deben ser configurables. No se debe asumir que el conjunto realizará sorteos mensuales.

**B.&#x20;**`ciclos_sorteo`

Cada ciclo representa una convocatoria periódica independiente.

- `id_ciclo`
- `nombre_ciclo`
- `fecha_inicio`
- `fecha_cierre_inscripcion`
- `fecha_revision`
- `fecha_ejecucion`
- `fecha_cierre`
- `estado`
- `id_configuracion`
- `observaciones`

Estados sugeridos:

`BORRADOR`, `ABIERTO`, `INSCRIPCIONES_CERRADAS`, `VALIDADO`, `SIMULADO`, `PENDIENTE_APROBACION`, `APROBADO`, `EJECUTADO`, `CERRADO`, `CANCELADO`.

**C.&#x20;**`reglas_excepcion`

Define las excepciones que el administrador puede configurar.

- `id_regla_excepcion`
- `nombre`
- `descripcion`
- `tipo_excepcion`
- `condiciones`
- `cupos_adicionales_maximos`
- `vigencia_desde`
- `vigencia_hasta`
- `requiere_aprobacion`
- `activa`

Las condiciones deben guardarse de manera estructurada y validada. Evitar ejecutar código arbitrario o expresiones Python almacenadas en la base de datos.

**D.&#x20;**`excepciones_unidad`

Registra la autorización de una excepción para una unidad determinada.

- `id_excepcion`
- `id_unidad`
- `id_regla_excepcion`
- `motivo`
- `fecha_solicitud`
- `fecha_aprobacion`
- `fecha_vencimiento`
- `estado`
- `usuario_aprobador`

**E.&#x20;**`aprobaciones`

Esencial para el mecanismo supervisado.

- `id_aprobacion`
- `id_sorteo`
- `usuario_revisor`
- `fecha_revision`
- `resultado_revision`
- `observaciones`
- `version_resultado`
- `hash_resultado`

**F.&#x20;**`resultados_simulacion`

Guarda las propuestas sin convertirlas en asignaciones definitivas.

- `id_resultado`
- `id_sorteo`
- `id_unidad`
- `id_vehiculo`
- `id_parqueadero`
- `estado_propuesta`
- `motivo`
- `es_excepcion`

### **Relaciones principales**

\#chatgpt-mermaid-\_r_376\_{font-family:-apple-system-body,ui-sans-serif,-apple-system,system-ui,"Segoe UI",Helvetica,"Apple Color Emoji",Arial,sans-serif,"Segoe UI Emoji","Segoe UI Symbol";font-size:16px;fill:rgb(237, 237, 237);}@keyframes edge-animation-frame{from{stroke-dashoffset:0;}}@keyframes dash{to{stroke-dashoffset:0;}}#chatgpt-mermaid-\_r_376\_ .edge-animation-slow{stroke-dasharray:9,5!important;stroke-dashoffset:900;animation:dash 50s linear infinite;stroke-linecap:round;}#chatgpt-mermaid-\_r_376\_ .edge-animation-fast{stroke-dasharray:9,5!important;stroke-dashoffset:900;animation:dash 20s linear infinite;stroke-linecap:round;}#chatgpt-mermaid-\_r_376\_ .error-icon{fill:rgb(48, 48, 48);}#chatgpt-mermaid-\_r_376\_ .error-text{fill:rgb(237, 237, 237);stroke:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_376\_ .edge-thickness-normal{stroke-width:1px;}#chatgpt-mermaid-\_r_376\_ .edge-thickness-thick{stroke-width:3.5px;}#chatgpt-mermaid-\_r_376\_ .edge-pattern-solid{stroke-dasharray:0;}#chatgpt-mermaid-\_r_376\_ .edge-thickness-invisible{stroke-width:0;fill:none;}#chatgpt-mermaid-\_r_376\_ .edge-pattern-dashed{stroke-dasharray:3;}#chatgpt-mermaid-\_r_376\_ .edge-pattern-dotted{stroke-dasharray:2;}#chatgpt-mermaid-\_r_376\_ .marker{fill:rgb(175, 175, 175);stroke:rgb(175, 175, 175);}#chatgpt-mermaid-\_r_376\_ .marker.cross{stroke:rgb(175, 175, 175);}#chatgpt-mermaid-\_r_376\_ svg{font-family:-apple-system-body,ui-sans-serif,-apple-system,system-ui,"Segoe UI",Helvetica,"Apple Color Emoji",Arial,sans-serif,"Segoe UI Emoji","Segoe UI Symbol";font-size:16px;}#chatgpt-mermaid-\_r_376\_ p{margin:0;}#chatgpt-mermaid-\_r_376\_ .entityBox{fill:rgb(9, 23, 44);stroke:rgb(31, 78, 148);}#chatgpt-mermaid-\_r_376\_ .relationshipLabelBox{fill:rgb(48, 48, 48);opacity:0.7;background-color:rgb(48, 48, 48);}#chatgpt-mermaid-\_r_376\_ .relationshipLabelBox rect{opacity:0.5;}#chatgpt-mermaid-\_r_376\_ .labelBkg{background-color:rgba(48, 48, 48, 0.5);}#chatgpt-mermaid-\_r_376\_ .edgeLabel{background-color:rgb(0, 0, 0);}#chatgpt-mermaid-\_r_376\_ .edgeLabel .label rect{fill:rgb(0, 0, 0);}#chatgpt-mermaid-\_r_376\_ .edgeLabel .label text{fill:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_376\_ .edgeLabel .label{fill:rgb(31, 78, 148);font-size:14px;}#chatgpt-mermaid-\_r_376\_ .label{font-family:-apple-system-body,ui-sans-serif,-apple-system,system-ui,"Segoe UI",Helvetica,"Apple Color Emoji",Arial,sans-serif,"Segoe UI Emoji","Segoe UI Symbol";color:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_376\_ .edge-pattern-dashed{stroke-dasharray:8,8;}#chatgpt-mermaid-\_r_376\_ .node rect,#chatgpt-mermaid-\_r_376\_ .node circle,#chatgpt-mermaid-\_r_376\_ .node ellipse,#chatgpt-mermaid-\_r_376\_ .node polygon{fill:rgb(9, 23, 44);stroke:rgb(31, 78, 148);stroke-width:1px;}#chatgpt-mermaid-\_r_376\_ .relationshipLine{stroke:rgb(175, 175, 175);stroke-width:1px;fill:none;}#chatgpt-mermaid-\_r_376\_ .marker{fill:none!important;stroke:rgb(175, 175, 175)!important;stroke-width:1;}#chatgpt-mermaid-\_r_376\_ [data-look=neo].labelBkg{background-color:rgba(48, 48, 48, 0.5);}#chatgpt-mermaid-\_r_376\_ .node .neo-node{stroke:rgb(31, 78, 148);}#chatgpt-mermaid-\_r_376\_ [data-look="neo"].node rect,#chatgpt-mermaid-\_r_376\_ [data-look="neo"].cluster rect,#chatgpt-mermaid-\_r_376\_ [data-look="neo"].node polygon{stroke:url(#chatgpt-mermaid-\_r_376\_-gradient);filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_376\_ [data-look="neo"].swimlane.cluster rect{filter:none;}#chatgpt-mermaid-\_r_376\_ [data-look="neo"].node path{stroke:url(#chatgpt-mermaid-\_r_376\_-gradient);stroke-width:1px;}#chatgpt-mermaid-\_r_376\_ [data-look="neo"].node .outer-path{filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_376\_ [data-look="neo"].node .neo-line path{stroke:rgb(31, 78, 148);filter:none;}#chatgpt-mermaid-\_r_376\_ [data-look="neo"].node circle{stroke:url(#chatgpt-mermaid-\_r_376\_-gradient);filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_376\_ [data-look="neo"].node circle .state-start{fill:#000000;}#chatgpt-mermaid-\_r_376\_ [data-look="neo"].icon-shape .icon{fill:url(#chatgpt-mermaid-\_r_376\_-gradient);filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_376\_ [data-look="neo"].icon-shape .icon-neo path{stroke:url(#chatgpt-mermaid-\_r_376\_-gradient);filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_376\_ :root{--mermaid-font-family:-apple-system-body,ui-sans-serif,-apple-system,system-ui,"Segoe UI",Helvetica,"Apple Color Emoji",Arial,sans-serif,"Segoe UI Emoji","Segoe UI Symbol";}TORRESUNIDADES_RESIDENCIALESVEHICULOSEXCEPCIONES_UNIDADREGLAS_EXCEPCIONCONFIGURACION_PERIODOSCICLOS_SORTEOSORTEOSRESULTADOS_SIMULACIONAPROBACIONESASIGNACIONESPARQUEADEROSCOMPATIBILIDADESREGLAS_ASIGNACIONcontieneregistrasolicitaautorizaprogramacontienegenerarequiereregistrarecibevinculaocupadefineconfigura

### **Reglas técnicas obligatorias**

1. Una unidad recibe máximo un cupo por ciclo, salvo excepción autorizada.
2. La excepción debe permitir definir cuántos cupos adicionales, para qué vehículos y durante qué vigencia.
3. Una excepción no puede permitir ocupar un parqueadero incompatible o inhabilitado.
4. Un parqueadero no puede quedar asignado a dos vehículos en el mismo período.
5. Una unidad no puede recibir duplicados por ejecutar dos veces el mismo sorteo.
6. El resultado simulado debe conservar la semilla aleatoria, versión del algoritmo y versión de reglas.
7. Una modificación de las reglas después de la simulación debe invalidar la aprobación anterior y exigir nueva revisión.
8. La ejecución definitiva debe hacerse dentro de una transacción SQLite.
9. Los resultados históricos no deben eliminarse al liberar o cambiar una asignación.
10. La aplicación debe identificar las unidades que no pudieron obtener cupo y explicar por qué.

## **4. Los nueve prompts de construcción actualizados**

Los siguientes prompts están preparados para utilizarse secuencialmente en un asistente de programación. Cada uno incorpora tus cuatro decisiones.

# PROMPT 1. Arquitectura general del sistema

Actúa como arquitecto de software senior especializado en Python, SQLite y aplicaciones de escritorio Windows.

Diseña la arquitectura de un sistema de gestión y sorteo periódico de parqueaderos residenciales.

## Decisiones obligatorias

- Modalidad del sorteo: periódica, con frecuencia configurable.
- Mecanismo: supervisado. Ningún sorteo puede convertirse en definitivo sin revisión y aprobación explícita.
- Excepciones: configurables por un administrador autorizado.
- Equipos: individual. La aplicación se instalará y utilizará en un solo computador Windows.
- Funcionamiento local, sin dependencia de Internet.

## Tecnologías

- Python 3.
- CustomTkinter o Tkinter.
- SQLite mediante sqlite3.
- Tkinter Canvas para el plano visual.
- OpenPyXL para Excel.
- ReportLab para PDF.
- PyInstaller para generar el ejecutable.

## Requisitos

Diseña una arquitectura modular con separación entre interfaz, controladores, servicios, modelos y repositorios.

Incluye módulos para:

1. Unidades residenciales.
2. Vehículos.
3. Inventario de parqueaderos.
4. Compatibilidades.
5. Configuración de períodos.
6. Gestión de ciclos.
7. Reglas de asignación.
8. Excepciones configurables.
9. Simulación y supervisión del sorteo.
10. Aprobación y ejecución definitiva.
11. Historial y auditoría.
12. Reportes y respaldos.

Implementa un flujo en el que cada período tenga apertura, inscripción, cierre, validación, simulación, revisión, aprobación, ejecución y cierre.

No desarrolles una arquitectura distribuida ni multiusuario por red. Permite perfiles y roles locales si se requieren.

Entrega:

- Diagrama de arquitectura.
- Estructura de carpetas.
- Responsabilidad de cada módulo.
- Flujo de datos.
- Recomendaciones de seguridad.
- Plan de implementación incremental.

No escribas todo el código de una vez. Primero presenta la arquitectura y espera validación.

# PROMPT 2. Base de datos SQLite e inventario

Implementa el modelo de datos SQLite para el sistema de gestión periódica de parqueaderos.

## Requisitos de datos mínimos

Unidad residencial:

- Identificador técnico autogenerado.
- Torre.
- Número de apartamento.
- Restricción única para torre + apartamento.

Vehículo:

- Unidad asociada.
- Tipo: moto, carro, camioneta, bicicleta o moto eléctrica.
- Placa cuando aplique.
- Identificador único o número de chasis obligatorio para vehículos eléctricos.
- Estado activo o inactivo.

No almacenar nombres de propietarios, residentes, documentos de identidad, teléfonos, correos ni datos personales innecesarios.

Parqueaderos:

- Código único.
- Nivel o sótano.
- Zona.
- Ubicación.
- Largo.
- Ancho.
- Área calculada.
- Altura máxima.
- Tipos de vehículo permitidos.
- Tipo de uso: discapacidad, visitante, general o personal de trabajo.
- Estado: disponible, asignado, reservado o inhabilitado.

## Tablas adicionales

Crea también:

- compatibilidades;
- configuracion_periodos;
- ciclos_sorteo;
- reglas_asignacion;
- reglas_excepcion;
- excepciones_unidad;
- sorteos;
- resultados_simulacion;
- aprobaciones;
- asignaciones;
- usuarios;
- auditoria;
- historial_estados.

## Requisitos técnicos

- Claves foráneas habilitadas.
- Índices únicos para placas e identificadores cuando existan.
- Validación de datos.
- Migraciones de esquema.
- Fechas en formato ISO.
- Transacciones.
- Restricciones para evitar duplicados.
- Historial sin borrado físico de asignaciones.

Entrega el SQL completo, las clases de modelos y los repositorios CRUD. Incluye datos de prueba ficticios y pruebas de integridad.

# PROMPT 3. Gestión de unidades y vehículos

Construye las pantallas y operaciones para gestionar unidades residenciales y vehículos.

## Unidad

Registrar exclusivamente:

- Torre.
- Número de apartamento.
- ID técnico autogenerado.

## Vehículo

Registrar:

- Tipo de vehículo.
- Placa cuando corresponda.
- Número de chasis o identificador único obligatorio para eléctricos.
- Estado activo/inactivo.

Una unidad puede registrar varios vehículos, pero esto no significa que tenga derecho automático a varios parqueaderos.

Implementa:

- Crear, editar, consultar y desactivar.
- Validar placas duplicadas.
- Validar identificadores duplicados.
- Evitar registros incompletos.
- Conservar historial.
- Consultar vehículos vinculados a una unidad.

La interfaz debe ser clara, sencilla y profesional.

No incorporar campos de propietarios ni datos personales adicionales.

Incluye validaciones, mensajes de error y pruebas.

# PROMPT 4. Motor de reglas y excepciones configurables

Desarrolla el motor de reglas de asignación de parqueaderos.

## Regla general

Una unidad residencial puede recibir máximo un parqueadero por ciclo periódico, sin importar cuántos vehículos tenga registrados.

Ejemplos:

- Dos carros: máximo un cupo.
- Un carro y una moto: máximo un cupo.
- Una moto y una moto eléctrica: máximo un cupo por regla general.

## Excepciones

El administrador autorizado debe poder configurar:

- Tipos de excepciones.
- Condiciones de aplicación.
- Número máximo de cupos adicionales.
- Tipos de vehículos beneficiados.
- Vigencia.
- Requisitos de autorización.
- Estado activo/inactivo.

Ejemplo:\
Una unidad con moto convencional y moto eléctrica podrá recibir un cupo para cada una únicamente si existe una excepción configurada, vigente y aprobada.

## Restricciones obligatorias

Una excepción nunca puede:

- Asignar un espacio incompatible.
- Utilizar un parqueadero inhabilitado.
- Ocupar un espacio ya asignado.
- Superar el máximo autorizado.
- Aplicarse fuera de su vigencia.

Registra quién aprobó la excepción y cuándo.

Implementa un motor de reglas separado de la interfaz. Las reglas deben poder modificarse mediante parámetros sin editar el código.

Versiona las reglas y conserva una copia de su configuración para cada sorteo.

Incluye pruebas unitarias de los escenarios normales y excepcionales.

# PROMPT 5. Ciclos periódicos, simulación y sorteo supervisado

Construye el módulo principal de sorteos.

## Modalidad periódica

Permite configurar:

- Frecuencia: mensual, trimestral, semestral, anual o personalizada.
- Fecha de apertura.
- Fecha de cierre de inscripciones.
- Fecha de revisión.
- Fecha prevista de ejecución.
- Fecha de cierre del período.

Cada período debe crear un ciclo independiente.

## Mecanismo supervisado

Implementa las etapas:

1. Crear ciclo.
2. Abrir inscripciones.
3. Cerrar inscripciones.
4. Validar información.
5. Simular sorteo.
6. Presentar resultados provisionales.
7. Revisar conflictos y excepciones.
8. Aprobar resultados.
9. Ejecutar asignaciones definitivas.
10. Cerrar período y generar informe.

El sistema nunca debe ejecutar asignaciones definitivas automáticamente.

## Motor de sorteo

Debe:

- Comprobar disponibilidad.
- Comprobar compatibilidad.
- Aplicar límite de cupos por unidad.
- Aplicar excepciones autorizadas.
- Evitar duplicados.
- Respetar usos especiales.
- Explicar por qué una unidad no recibió cupo.

La simulación no debe modificar las asignaciones definitivas.

## Reproducibilidad y auditoría

Guardar:

- Semilla aleatoria.
- Versión del algoritmo.
- Versión de reglas.
- Fecha y hora.
- Datos de entrada utilizados o una instantánea verificable.
- Resultados.
- Identidad del usuario que ejecutó y aprobó.

Si cambian las reglas o los datos relevantes después de la simulación, invalida la aprobación y exige una nueva simulación y revisión.

La ejecución definitiva debe ser atómica mediante una transacción SQLite.

Incluye pruebas de concurrencia lógica, duplicados, excepciones y ausencia de combinaciones válidas.

# PROMPT 6. Plano visual de parqueaderos

Desarrolla un módulo gráfico con Tkinter Canvas para visualizar los parqueaderos.

Debe permitir:

- Dibujar espacios por sótano, nivel y zona.
- Identificar cada espacio mediante su código.
- Mostrar dimensiones.
- Diferenciar estados: disponible, asignado, reservado e inhabilitado.
- Mostrar el tipo de uso.
- Consultar compatibilidad.
- Visualizar asignaciones definitivas y resultados simulados con distinción visual.

Incluye filtros por:

- Nivel.
- Zona.
- Estado.
- Tipo de uso.
- Tipo de vehículo.

El plano debe permitir identificar visualmente las propuestas del sorteo sin modificar la base de datos.

La asignación definitiva solo se actualizará después de la aprobación y ejecución del ciclo.

Optimiza el dibujo para equipos Windows de recursos limitados.

Incluye una opción para imprimir o exportar el plano.

# PROMPT 7. Reportes periódicos y estadísticas

Construye el módulo de reportes del sistema.

Debe generar informes por ciclo periódico y reportes históricos.

Incluye:

- Inventario total de parqueaderos.
- Disponibles, asignados, reservados e inhabilitados.
- Unidades participantes.
- Vehículos registrados.
- Resultados de simulación.
- Asignaciones aprobadas.
- Unidades sin asignación.
- Excepciones aplicadas.
- Motivos de exclusión.
- Historial de ciclos.
- Cambios de asignaciones.

Exporta a Excel con OpenPyXL y PDF con ReportLab.

Cada informe debe mostrar:

- Identificador del ciclo.
- Período.
- Fecha de generación.
- Estado del sorteo.
- Responsable de revisión y aprobación, cuando corresponda.
- Versión de reglas y algoritmo.

Diferencia claramente los resultados provisionales de las asignaciones definitivas.

No incluyas datos personales innecesarios.

# PROMPT 8. Seguridad local, auditoría, respaldos e instalación

Implementa la seguridad y distribución de la aplicación para un solo equipo Windows 10/11.

## Seguridad

- Roles locales: administrador y operador, como mínimo.
- Contraseñas almacenadas con hash seguro.
- Validación de permisos antes de modificar reglas, aprobar excepciones o ejecutar sorteos.
- No almacenar contraseñas en texto plano.
- Registrar operaciones importantes.

## Auditoría

Registrar:

- Usuario.
- Fecha y hora.
- Acción.
- Entidad afectada.
- Valores anteriores y nuevos cuando corresponda.
- Ciclo relacionado.

## Respaldos

- Copia de seguridad de SQLite.
- Restauración controlada.
- Validación de integridad.
- Respaldo antes de ejecutar asignaciones definitivas.
- Respaldo antes de migraciones.

Utiliza la API de respaldo de SQLite o una estrategia compatible con sus transacciones. No copies sin control una base de datos abierta.

## Instalación

Empaqueta con PyInstaller para Windows.

La base de datos y los respaldos deben estar en una ubicación persistente y separada del ejecutable.

La aplicación debe funcionar sin Internet y no depender de servicios externos.

Entrega instrucciones de instalación, actualización, respaldo y recuperación.

# PROMPT 9. Auditoría integral y pruebas de aceptación

Realiza una revisión integral del sistema de gestión periódica de parqueaderos.

Comprueba los siguientes escenarios:

1. Unidad con un vehículo y un cupo compatible.
2. Unidad con dos carros y máximo un cupo.
3. Unidad con carro y moto y máximo un cupo.
4. Unidad con moto y moto eléctrica sin excepción: máximo un cupo.
5. Unidad con moto y moto eléctrica con excepción aprobada: posibilidad de dos cupos compatibles.
6. Excepción vencida: no debe aplicarse.
7. Excepción inactiva: no debe aplicarse.
8. Excepción sin aprobación: no debe aplicarse cuando la regla exija aprobación.
9. Parqueadero incompatible: no debe asignarse.
10. Parqueadero inhabilitado: no debe asignarse.
11. Parqueadero reservado para uso especial: debe respetar sus restricciones.
12. Dos unidades que compiten por el mismo espacio: no deben recibir la misma asignación.
13. Ciclo sin disponibilidad suficiente: debe informar las unidades no asignadas.
14. Simulación sin aprobación: no debe modificar asignaciones definitivas.
15. Cambio de reglas después de la aprobación: debe invalidar la aprobación anterior.
16. Ejecución repetida: no debe duplicar asignaciones.
17. Error durante la ejecución: debe revertir toda la transacción.
18. Cierre del ciclo: debe conservar historial.
19. Nuevo período: debe permitir iniciar otro ciclo sin perder el anterior.
20. Restauración de respaldo: debe recuperar la información.

Verifica:

- Integridad de SQLite.
- Claves foráneas.
- Restricciones únicas.
- Auditoría.
- Versionado de reglas.
- Reproducibilidad del sorteo.
- Permisos.
- Rendimiento en un equipo de recursos limitados.

No declares el sistema listo hasta que todas las pruebas críticas pasen.

Entrega un informe de errores, riesgos, correcciones y resultados de aceptación.

## **5. Cambios que debes tener presentes durante la construcción**

Hay cinco decisiones técnicas especialmente importantes:

1\. **Separar ciclo y sorteo:** un ciclo es el período administrativo; dentro de él puede haber una simulación y, si se requiere, nuevas simulaciones corregidas. Solo una ejecución aprobada puede generar asignaciones definitivas.

2\. **No automatizar la aprobación:** el calendario organiza los períodos, pero no autoriza al sistema a asignar cupos sin intervención humana.

3\. **Versionar excepciones y reglas:** cada sorteo debe conservar exactamente las condiciones que utilizó, aunque el administrador las cambie posteriormente.

4\. **Congelar los datos de entrada:** al cerrar las inscripciones y preparar una simulación, se debe conservar una instantánea de los vehículos, unidades, espacios y reglas utilizados. Así se puede explicar y reproducir el resultado.

5\. **Mantener una sola fuente de datos:** el computador individual será el equipo principal y la base SQLite local será la fuente oficial. No se debe crear una segunda base independiente para cada período.

## **6. Plan recomendado de desarrollo**

1. **Fase 1. Fundamentos**

   Base de datos, unidades, vehículos e inventario de parqueaderos.

   Primero
2. **Fase 2. Configuración**

   Períodos, reglas generales, compatibilidades y excepciones.
3. **Fase 3. Sorteo supervisado**

   Simulación, revisión, aprobación y ejecución transaccional.
4. **Fase 4. Visualización**

   Plano gráfico, reportes y estadísticas.
5. **Fase 5. Protección y entrega**

   Auditoría, respaldos, pruebas, instalación y ejecutable Windows.

## **7. Dos aspectos que conviene definir antes de programar el calendario**

No impiden construir la estructura inicial, pero sí afectan el comportamiento de los ciclos:

- **Renovación de asignaciones:** si cada período se hace un sorteo nuevo desde cero o si las asignaciones se mantienen y solo participan las unidades que deben renovar.
- **Participación:** si todas las unidades con vehículos activos entran automáticamente en cada período o si deben inscribirse/confirmar su participación.

Mi recomendación técnica es dejar ambas opciones configurables, con valores iniciales definidos por el administrador, para no tener que modificar el código cuando cambie el reglamento del conjunto.

Con estas decisiones, la arquitectura y los nueve prompts quedan alineados con un sistema periódico, supervisado, configurable y de operación individual.