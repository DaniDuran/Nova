PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS versiones_esquema (
    version INTEGER PRIMARY KEY,
    aplicada_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tipos_vehiculos (
    id INTEGER PRIMARY KEY,
    codigo TEXT NOT NULL UNIQUE,
    nombre TEXT NOT NULL UNIQUE,
    orden INTEGER NOT NULL UNIQUE CHECK (orden > 0),
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1))
);

CREATE TABLE IF NOT EXISTS tipos_parqueaderos (
    id INTEGER PRIMARY KEY,
    codigo TEXT NOT NULL UNIQUE,
    nombre TEXT NOT NULL UNIQUE,
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1))
);

CREATE TABLE IF NOT EXISTS unidades_residenciales (
    id INTEGER PRIMARY KEY,
    torre TEXT NOT NULL CHECK (length(trim(torre)) > 0),
    apartamento TEXT NOT NULL CHECK (length(trim(apartamento)) > 0),
    estado TEXT NOT NULL DEFAULT 'ACTIVA' CHECK (estado IN ('ACTIVA', 'INACTIVA')),
    observaciones TEXT NOT NULL DEFAULT '',
    creada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    actualizada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (torre, apartamento)
);
CREATE INDEX IF NOT EXISTS idx_unidades_torre_apartamento
    ON unidades_residenciales (torre, apartamento);
CREATE INDEX IF NOT EXISTS idx_unidades_estado ON unidades_residenciales (estado);

CREATE TABLE IF NOT EXISTS vehiculos (
    id INTEGER PRIMARY KEY,
    unidad_id INTEGER NOT NULL REFERENCES unidades_residenciales(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    tipo_vehiculo_id INTEGER NOT NULL REFERENCES tipos_vehiculos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    placa TEXT COLLATE NOCASE UNIQUE,
    identificador_unico TEXT COLLATE NOCASE UNIQUE,
    marca TEXT NOT NULL DEFAULT '',
    modelo TEXT NOT NULL DEFAULT '',
    caracteristicas TEXT NOT NULL DEFAULT '',
    estado TEXT NOT NULL DEFAULT 'ACTIVO' CHECK (estado IN ('ACTIVO', 'INACTIVO')),
    creado_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    actualizado_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (placa IS NULL OR length(trim(placa)) > 0),
    CHECK (identificador_unico IS NULL OR length(trim(identificador_unico)) > 0)
);
CREATE INDEX IF NOT EXISTS idx_vehiculos_unidad ON vehiculos (unidad_id);
CREATE INDEX IF NOT EXISTS idx_vehiculos_tipo_estado ON vehiculos (tipo_vehiculo_id, estado);

CREATE TABLE IF NOT EXISTS parqueaderos (
    id INTEGER PRIMARY KEY,
    codigo TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(codigo)) > 0),
    nivel TEXT NOT NULL DEFAULT '',
    zona TEXT NOT NULL DEFAULT '',
    ubicacion TEXT NOT NULL DEFAULT '',
    tipo_parqueadero_id INTEGER NOT NULL REFERENCES tipos_parqueaderos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    es_accesible INTEGER NOT NULL DEFAULT 0 CHECK (es_accesible IN (0, 1)),
    ancho_m REAL CHECK (ancho_m IS NULL OR ancho_m > 0),
    largo_m REAL CHECK (largo_m IS NULL OR largo_m > 0),
    altura_max_m REAL CHECK (altura_max_m IS NULL OR altura_max_m > 0),
    restricciones TEXT NOT NULL DEFAULT '',
    observaciones TEXT NOT NULL DEFAULT '',
    estado TEXT NOT NULL DEFAULT 'DISPONIBLE'
        CHECK (estado IN ('DISPONIBLE', 'ASIGNADO', 'RESERVADO', 'INHABILITADO')),
    creado_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    actualizado_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_parqueaderos_estado_tipo
    ON parqueaderos (estado, tipo_parqueadero_id);
CREATE INDEX IF NOT EXISTS idx_parqueaderos_ubicacion ON parqueaderos (nivel, zona, ubicacion);

CREATE TABLE IF NOT EXISTS compatibilidades (
    tipo_vehiculo_id INTEGER NOT NULL REFERENCES tipos_vehiculos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    tipo_parqueadero_id INTEGER NOT NULL REFERENCES tipos_parqueaderos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    compatible INTEGER NOT NULL DEFAULT 0 CHECK (compatible IN (0, 1)),
    actualizada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (tipo_vehiculo_id, tipo_parqueadero_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS configuracion_periodos (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL DEFAULT 'Ciclo configurable',
    frecuencia TEXT NOT NULL DEFAULT 'PERSONALIZADA'
        CHECK (frecuencia IN ('MENSUAL', 'TRIMESTRAL', 'SEMESTRAL', 'ANUAL', 'PERSONALIZADA')),
    duracion_dias INTEGER CHECK (duracion_dias IS NULL OR duracion_dias > 0),
    dias_inscripcion INTEGER NOT NULL DEFAULT 0 CHECK (dias_inscripcion >= 0),
    dias_revision INTEGER NOT NULL DEFAULT 0 CHECK (dias_revision >= 0),
    activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1)),
    creada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY,
    nombre_usuario TEXT NOT NULL UNIQUE COLLATE NOCASE,
    hash_contrasena TEXT NOT NULL,
    rol TEXT NOT NULL CHECK (rol IN ('ADMINISTRADOR', 'OPERADOR')),
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
    ultimo_acceso TEXT,
    creado_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS ciclos_sorteo (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    configuracion_periodo_id INTEGER REFERENCES configuracion_periodos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    fecha_inicio TEXT,
    fecha_cierre_inscripcion TEXT,
    fecha_revision TEXT,
    fecha_ejecucion_prevista TEXT,
    fecha_cierre TEXT,
    estado TEXT NOT NULL DEFAULT 'BORRADOR'
        CHECK (estado IN ('BORRADOR', 'ABIERTO', 'INSCRIPCIONES_CERRADAS', 'VALIDADO',
                         'SIMULADO', 'PENDIENTE_APROBACION', 'APROBADO', 'EJECUTADO',
                         'CERRADO', 'CANCELADO')),
    observaciones TEXT NOT NULL DEFAULT '',
    creado_por INTEGER REFERENCES usuarios(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    creado_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    cerrado_en TEXT
);
CREATE INDEX IF NOT EXISTS idx_ciclos_estado_fecha ON ciclos_sorteo (estado, fecha_inicio);

CREATE TABLE IF NOT EXISTS participaciones_ciclo (
    ciclo_id INTEGER NOT NULL REFERENCES ciclos_sorteo(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    unidad_id INTEGER NOT NULL REFERENCES unidades_residenciales(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    participa INTEGER NOT NULL DEFAULT 0 CHECK (participa IN (0, 1)),
    tipo_residente TEXT NOT NULL DEFAULT 'PROPIETARIO'
        CHECK (tipo_residente IN ('PROPIETARIO', 'ARRENDATARIO')),
    prioridad_discapacidad INTEGER NOT NULL DEFAULT 0 CHECK (prioridad_discapacidad IN (0, 1)),
    observaciones TEXT NOT NULL DEFAULT '',
    actualizada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (ciclo_id, unidad_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS configuracion_sorteo (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL,
    actualizada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS reglas_asignacion (
    id INTEGER PRIMARY KEY,
    version INTEGER NOT NULL UNIQUE CHECK (version > 0),
    nombre TEXT NOT NULL,
    max_asignaciones_por_unidad INTEGER NOT NULL DEFAULT 1 CHECK (max_asignaciones_por_unidad >= 0),
    regla_prioridad TEXT NOT NULL CHECK (regla_prioridad IN ('PREFERIR_PRIORITARIOS', 'SOLO_PRIORITARIOS')),
    tratamiento_cupos_prioritarios TEXT NOT NULL
        CHECK (tratamiento_cupos_prioritarios IN ('liberar_en_fase_general', 'mantener_reservados')),
    tipos_parqueaderos_prioritarios TEXT NOT NULL,
    tipos_vehiculos_prioritarios TEXT NOT NULL,
    porcentaje_propietarios INTEGER NOT NULL DEFAULT 70 CHECK (porcentaje_propietarios BETWEEN 0 AND 100),
    porcentaje_arrendatarios INTEGER NOT NULL DEFAULT 30 CHECK (porcentaje_arrendatarios BETWEEN 0 AND 100),
    activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1)),
    creado_por INTEGER REFERENCES usuarios(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    creada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_reglas_asignacion_activa
    ON reglas_asignacion (activa) WHERE activa = 1;

CREATE TABLE IF NOT EXISTS reglas_excepcion (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE,
    descripcion TEXT NOT NULL DEFAULT '',
    tipo_excepcion TEXT NOT NULL,
    cupos_adicionales_maximos INTEGER NOT NULL DEFAULT 0 CHECK (cupos_adicionales_maximos >= 0),
    vigencia_desde TEXT,
    vigencia_hasta TEXT,
    requiere_aprobacion INTEGER NOT NULL DEFAULT 1 CHECK (requiere_aprobacion IN (0, 1)),
    activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1)),
    creada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS excepciones_unidad (
    id INTEGER PRIMARY KEY,
    unidad_id INTEGER NOT NULL REFERENCES unidades_residenciales(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    regla_excepcion_id INTEGER NOT NULL REFERENCES reglas_excepcion(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    ciclo_id INTEGER REFERENCES ciclos_sorteo(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    motivo TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'PENDIENTE'
        CHECK (estado IN ('PENDIENTE', 'APROBADA', 'RECHAZADA', 'VENCIDA', 'REVOCADA')),
    solicitada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    aprobada_en TEXT,
    aprobada_por INTEGER REFERENCES usuarios(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    vence_en TEXT
);
CREATE INDEX IF NOT EXISTS idx_excepciones_unidad_estado ON excepciones_unidad (unidad_id, estado);

CREATE TABLE IF NOT EXISTS sorteos (
    id INTEGER PRIMARY KEY,
    uuid TEXT NOT NULL UNIQUE,
    ciclo_id INTEGER NOT NULL REFERENCES ciclos_sorteo(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    regla_asignacion_id INTEGER REFERENCES reglas_asignacion(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    numero_simulacion INTEGER NOT NULL CHECK (numero_simulacion > 0),
    estado TEXT NOT NULL DEFAULT 'SIMULACION'
        CHECK (estado IN ('SIMULACION', 'PENDIENTE_REVISION', 'APROBADO', 'EJECUTADO', 'INVALIDADO')),
    semilla_aleatoria TEXT NOT NULL,
    version_algoritmo TEXT NOT NULL,
    version_reglas TEXT NOT NULL,
    hash_entradas TEXT NOT NULL,
    instantanea_entradas TEXT NOT NULL,
    iniciado_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    finalizado_en TEXT,
    ejecutado_por INTEGER REFERENCES usuarios(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    UNIQUE (ciclo_id, numero_simulacion)
);
CREATE INDEX IF NOT EXISTS idx_sorteos_ciclo_estado ON sorteos (ciclo_id, estado);

CREATE TABLE IF NOT EXISTS fases_sorteo (
    id INTEGER PRIMARY KEY,
    sorteo_id INTEGER NOT NULL REFERENCES sorteos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    orden INTEGER NOT NULL CHECK (orden BETWEEN 1 AND 12),
    codigo TEXT NOT NULL,
    nombre TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'PENDIENTE'
        CHECK (estado IN ('PENDIENTE', 'EN_CURSO', 'COMPLETADA', 'OMITIDA', 'PAUSADA')),
    participantes_habilitados INTEGER NOT NULL DEFAULT 0 CHECK (participantes_habilitados >= 0),
    parqueaderos_disponibles INTEGER NOT NULL DEFAULT 0 CHECK (parqueaderos_disponibles >= 0),
    ganadores INTEGER NOT NULL DEFAULT 0 CHECK (ganadores >= 0),
    iniciada_en TEXT,
    finalizada_en TEXT,
    UNIQUE (sorteo_id, orden),
    UNIQUE (sorteo_id, codigo)
);

CREATE TABLE IF NOT EXISTS participantes_sorteo (
    fase_sorteo_id INTEGER NOT NULL REFERENCES fases_sorteo(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    unidad_id INTEGER NOT NULL REFERENCES unidades_residenciales(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    habilitado INTEGER NOT NULL DEFAULT 1 CHECK (habilitado IN (0, 1)),
    es_prioritario INTEGER NOT NULL DEFAULT 0 CHECK (es_prioritario IN (0, 1)),
    motivo_exclusion TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (fase_sorteo_id, vehiculo_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS resultados_simulacion (
    id INTEGER PRIMARY KEY,
    sorteo_id INTEGER NOT NULL REFERENCES sorteos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    fase_sorteo_id INTEGER NOT NULL REFERENCES fases_sorteo(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    unidad_id INTEGER NOT NULL REFERENCES unidades_residenciales(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    parqueadero_id INTEGER REFERENCES parqueaderos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    estado TEXT NOT NULL CHECK (estado IN ('ASIGNADO', 'SIN_ASIGNACION', 'EXCLUIDO')),
    es_prioritario INTEGER NOT NULL DEFAULT 0 CHECK (es_prioritario IN (0, 1)),
    motivo TEXT NOT NULL DEFAULT '',
    creado_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (sorteo_id, vehiculo_id),
    CHECK ((estado = 'ASIGNADO' AND parqueadero_id IS NOT NULL)
        OR (estado <> 'ASIGNADO' AND parqueadero_id IS NULL))
);
CREATE INDEX IF NOT EXISTS idx_resultados_sorteo_fase ON resultados_simulacion (sorteo_id, fase_sorteo_id);

CREATE TABLE IF NOT EXISTS aprobaciones (
    id INTEGER PRIMARY KEY,
    sorteo_id INTEGER NOT NULL REFERENCES sorteos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    usuario_revisor INTEGER REFERENCES usuarios(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    nombre_revisor TEXT NOT NULL,
    resultado_revision TEXT NOT NULL CHECK (resultado_revision IN ('APROBADO', 'RECHAZADO')),
    observaciones TEXT NOT NULL DEFAULT '',
    version_resultado TEXT NOT NULL,
    hash_resultado TEXT NOT NULL,
    revisada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_aprobaciones_sorteo ON aprobaciones (sorteo_id, revisada_en);

CREATE TABLE IF NOT EXISTS asignaciones (
    id INTEGER PRIMARY KEY,
    ciclo_id INTEGER NOT NULL REFERENCES ciclos_sorteo(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    sorteo_id INTEGER NOT NULL REFERENCES sorteos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    resultado_id INTEGER NOT NULL UNIQUE REFERENCES resultados_simulacion(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    unidad_id INTEGER NOT NULL REFERENCES unidades_residenciales(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    parqueadero_id INTEGER NOT NULL REFERENCES parqueaderos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    fase_sorteo_id INTEGER NOT NULL REFERENCES fases_sorteo(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    es_prioritaria INTEGER NOT NULL DEFAULT 0 CHECK (es_prioritaria IN (0, 1)),
    asignada_por INTEGER REFERENCES usuarios(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    asignada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (ciclo_id, vehiculo_id),
    UNIQUE (ciclo_id, parqueadero_id)
);
CREATE INDEX IF NOT EXISTS idx_asignaciones_ciclo_unidad ON asignaciones (ciclo_id, unidad_id);

CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY,
    usuario_id INTEGER REFERENCES usuarios(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    nombre_usuario TEXT NOT NULL DEFAULT '',
    accion TEXT NOT NULL,
    entidad TEXT NOT NULL,
    entidad_id TEXT,
    ciclo_id INTEGER REFERENCES ciclos_sorteo(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    datos_anteriores TEXT,
    datos_nuevos TEXT,
    detalle TEXT NOT NULL DEFAULT '',
    ocurrido_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_auditoria_fecha ON auditoria (ocurrido_en);
CREATE INDEX IF NOT EXISTS idx_auditoria_entidad ON auditoria (entidad, entidad_id);

CREATE TABLE IF NOT EXISTS historial_estados (
    id INTEGER PRIMARY KEY,
    entidad TEXT NOT NULL,
    entidad_id INTEGER NOT NULL,
    estado_anterior TEXT,
    estado_nuevo TEXT NOT NULL,
    usuario_id INTEGER REFERENCES usuarios(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    motivo TEXT NOT NULL DEFAULT '',
    ocurrido_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_historial_entidad ON historial_estados (entidad, entidad_id, ocurrido_en);

CREATE TABLE IF NOT EXISTS respaldos (
    id INTEGER PRIMARY KEY,
    ruta TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('MANUAL', 'AUTOMATICO', 'PREVIO_A_SORTEO', 'PREVIO_A_MIGRACION')),
    estado TEXT NOT NULL DEFAULT 'COMPLETADO' CHECK (estado IN ('COMPLETADO', 'FALLIDO')),
    tamano_bytes INTEGER CHECK (tamano_bytes IS NULL OR tamano_bytes >= 0),
    hash_sha256 TEXT,
    creado_por INTEGER REFERENCES usuarios(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    creado_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    detalle TEXT NOT NULL DEFAULT ''
);

CREATE TRIGGER IF NOT EXISTS trg_asignaciones_no_update
BEFORE UPDATE ON asignaciones
BEGIN
    SELECT RAISE(ABORT, 'Las asignaciones históricas son inmutables.');
END;

CREATE TRIGGER IF NOT EXISTS trg_asignaciones_no_delete
BEFORE DELETE ON asignaciones
BEGIN
    SELECT RAISE(ABORT, 'Las asignaciones históricas no se eliminan.');
END;

CREATE TRIGGER IF NOT EXISTS trg_resultados_finales_no_update
BEFORE UPDATE ON resultados_simulacion
WHEN EXISTS (SELECT 1 FROM sorteos WHERE id=OLD.sorteo_id AND estado IN ('APROBADO', 'EJECUTADO'))
BEGIN
    SELECT RAISE(ABORT, 'Los resultados aprobados son inmutables.');
END;

CREATE TRIGGER IF NOT EXISTS trg_resultados_finales_no_delete
BEFORE DELETE ON resultados_simulacion
WHEN EXISTS (SELECT 1 FROM sorteos WHERE id=OLD.sorteo_id AND estado IN ('APROBADO', 'EJECUTADO'))
BEGIN
    SELECT RAISE(ABORT, 'Los resultados aprobados no se eliminan.');
END;

CREATE TRIGGER IF NOT EXISTS trg_aprobaciones_no_update
BEFORE UPDATE ON aprobaciones
BEGIN
    SELECT RAISE(ABORT, 'Las aprobaciones históricas son inmutables.');
END;

CREATE TRIGGER IF NOT EXISTS trg_aprobaciones_no_delete
BEFORE DELETE ON aprobaciones
BEGIN
    SELECT RAISE(ABORT, 'Las aprobaciones históricas no se eliminan.');
END;
