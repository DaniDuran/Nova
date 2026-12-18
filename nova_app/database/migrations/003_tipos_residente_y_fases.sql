CREATE TABLE fases_sorteo_nueva (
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

INSERT INTO fases_sorteo_nueva (
    id, sorteo_id, orden, codigo, nombre, estado, participantes_habilitados,
    parqueaderos_disponibles, ganadores, iniciada_en, finalizada_en
)
SELECT id, sorteo_id, orden, codigo, nombre, estado, participantes_habilitados,
       parqueaderos_disponibles, ganadores, iniciada_en, finalizada_en
FROM fases_sorteo;

DROP TABLE fases_sorteo;
ALTER TABLE fases_sorteo_nueva RENAME TO fases_sorteo;
