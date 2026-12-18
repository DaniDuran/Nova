# Versionado del esquema SQLite

`schema.sql` define el esquema actual (versión 3). `connection.py` registra las versiones en `versiones_esquema` y `PRAGMA user_version`; cada cambio futuro debe agregarse como una migración SQL numerada y aumentar `SCHEMA_VERSION` antes de distribuirlo. La migración `002_parqueaderos_accesibles.sql` agrega a las bases de la versión 1 una marca independiente para cupos prioritarios por discapacidad. La migración `003_tipos_residente_y_fases.sql` conserva las participaciones anteriores como propietarios, agrega porcentajes de reparto predeterminados 70/30 y amplía las fases para separar propietarios y arrendatarios.

Las copias de seguridad anotan la versión SQLite y la restauración rechaza esquemas no compatibles. No edite ni elimine migraciones que ya se hayan usado para crear bases de usuarios.
