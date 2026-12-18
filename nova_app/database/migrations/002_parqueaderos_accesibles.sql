ALTER TABLE parqueaderos
ADD COLUMN es_accesible INTEGER NOT NULL DEFAULT 0 CHECK (es_accesible IN (0, 1));
