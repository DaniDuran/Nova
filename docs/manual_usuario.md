# NOVA-app · Manual de usuario

## Primer inicio

1. Abra NOVA-app. En el primer inicio aparecerá el formulario para crear el administrador local.
2. Cree un nombre de usuario de 3 a 32 caracteres y una contraseña de al menos 10 caracteres.
3. La contraseña se guarda mediante PBKDF2-HMAC-SHA256 con una sal aleatoria. No se puede recuperar; un administrador puede restablecerla desde **Configuración → Usuarios locales → Restablecer contraseña**.
4. Para agregar operadores, entre a **Configuración → Usuarios locales → Crear usuario**.

La base de datos y las reglas se conservan en `%LOCALAPPDATA%\NOVA-app\data\nova_app.sqlite3`. Registre solo la información personal necesaria para administrar el sorteo.

## Preparar una convocatoria

1. En **Unidades residenciales**, registre unidades manualmente o importe `templates/unidades.csv`. Revise la vista previa y exporte el reporte de errores si hay filas inválidas.
2. En **Parqueaderos**, registre el inventario manualmente o importe `templates/parqueaderos.csv`. La vista previa muestra tamaños y prioridad por discapacidad antes de guardar. Los espacios marcados **Discapacitado** participan en la fase prioritaria y conservan su tipo pequeño/grande para compatibilidad.
3. En **Compatibilidades**, configure los cruces de la matriz. NOVA-app no asignará un vehículo si no hay un espacio compatible disponible.
4. En **Configuración → Reglas del sorteo**, el administrador define el máximo por unidad, el reparto entre propietarios y arrendatarios, las prioridades y el intervalo entre asignaciones. El intervalo inicia en **4 segundos** y admite valores entre 1 y 60 segundos.
5. En **Ciclos y sorteos**, cree una convocatoria con nombre y fechas.
6. En **Participantes**, inscriba unidades en el ciclo y marque la prioridad por discapacidad. Para cambiar entre propietario y arrendatario, seleccione una unidad y pulse **Editar participante** o haga doble clic en su fila. Para actualizar varias a la vez, seleccione las filas, elija el tipo y pulse **Aplicar tipo**. También puede importar `templates/participantes.csv`.
7. En **Vehículos**, registre los vehículos de unidades activas inscritas. Las placas duplicadas se rechazan. También se puede importar `templates/vehiculos.csv`.
8. En **Ciclos y sorteos**, cierre las inscripciones antes de iniciar el sorteo.

Si necesita corregir participantes antes de sortear, seleccione el ciclo con inscripciones cerradas y use **Reabrir inscripciones**. Esta acción solo está disponible si aún no se han generado resultados para el sorteo.

Las importaciones aceptan archivos UTF-8 y presentan una vista previa antes de guardar.

## Eliminar registros

- En **Unidades residenciales**, **Vehículos** y **Parqueaderos**, seleccione varias filas con Ctrl/Mayús o pulse **Seleccionar todo** y luego **Eliminar**. La selección total aplica a las filas visibles según los filtros actuales. La aplicación pide confirmación y muestra los registros protegidos por vehículos, inscripciones, resultados o asignaciones; esos datos se conservan para proteger el historial.
- En **Participantes**, seleccione una o más unidades y use **Quitar inscripción** para retirarlas del ciclo abierto antes de iniciar un sorteo. Esto no elimina la unidad ni sus vehículos.
- En **Ciclos y sorteos**, un administrador puede seleccionar varios ciclos o pulsar **Seleccionar todo** y usar **Eliminar ciclos**. Debe escribir `ELIMINAR` para confirmar; se borran también las inscripciones, sorteos, resultados, aprobaciones y asignaciones de los ciclos seleccionados. Las unidades, vehículos y parqueaderos se conservan; los eventos de auditoría quedan sin vínculo a los ciclos eliminados.
- Las eliminaciones quedan anotadas en **Auditoría**; al borrar un ciclo, sus registros de auditoría anteriores permanecen sin vínculo al ciclo eliminado.

## Iniciar, revisar y finalizar el sorteo

1. En **Ciclos y sorteos**, seleccione el ciclo y pulse **Cerrar inscripciones**. Esto congela participantes y vehículos; todavía no finaliza el ciclo.
2. Abra **Ejecutar sorteo** y seleccione ese ciclo con inscripciones cerradas.
3. Pulse **Iniciar sorteo**. NOVA-app crea un respaldo automático, genera una semilla aleatoria segura, guarda una fotografía de las entradas y calcula las fases. La semilla y los hashes quedan disponibles en los registros de auditoría.
4. La animación presenta las placas y parqueaderos de propietarios. Al terminar esta etapa, la pantalla muestra los vehículos ganadores, los que quedaron sin cupo y un gráfico con la distribución de los cupos de propietarios. Pulse el botón circular **Iniciar arrendatarios** para comenzar esa etapa sin abrir otro aviso.
5. Al terminar arrendatarios, se muestran los resultados completos. Un usuario con perfil **Administrador** puede pulsar **Finalizar sorteo**. Esta acción aprueba los resultados, crea una copia de seguridad y aplica las asignaciones definitivas en una transacción. El ciclo pasa al estado **Ejecutado**.
6. Para finalizar la convocatoria, vuelva a **Ciclos y sorteos**, seleccione el ciclo en estado **Ejecutado** y pulse **Cerrar ciclo ejecutado**. El historial se conserva. Al crear un ciclo nuevo, los espacios previamente asignados vuelven a estar disponibles para esa convocatoria.

**Cerrar inscripciones** impide cambios a participantes y vehículos y permite sortear. **Cerrar ciclo ejecutado** se usa después de aprobar y ejecutar; termina la convocatoria y permite iniciar la siguiente.

La prioridad por discapacidad solo aplica a los vehículos y tipos de espacio habilitados por el administrador; no elimina la compatibilidad física. El máximo por unidad se comparte entre todas las fases. Un administrador puede repetir un sorteo pendiente o aprobado: debe indicar el motivo, el resultado anterior se conserva como INVALIDADO en el historial y se registra un nuevo sorteo. Un sorteo ejecutado no se repite; para otra convocatoria se crea un ciclo nuevo.

## Resultados y auditoría

- **Ganadores** presenta los resultados del sorteo y las asignaciones definitivas.
- **Reportes** permite exportar listados a CSV, Excel (XLSX) y PDF sin conexión. Seleccione un reporte y pulse el botón del formato para guardar el archivo.
- **Auditoría** muestra altas, cambios, importaciones, cierres, sorteos, aprobaciones, ejecuciones y respaldos.
- Los resultados aprobados y las asignaciones ejecutadas no se pueden editar desde NOVA-app.

## Respaldo y restauración

En **Configuración**:

- **Crear copia** guarda un archivo SQLite en la ubicación elegida.
- **Restaurar copia** valida la integridad de la base, guarda primero una copia del estado actual, restaura el archivo elegido y cierra la aplicación para volver a iniciar sesión.
- Guarde una copia adicional en un medio separado del computador. Restaurar reemplaza los datos actuales por los del archivo seleccionado.

Las copias automáticas previas al sorteo y a la ejecución definitiva quedan en `%LOCALAPPDATA%\NOVA-app\data\backups`.

## Limpiar sistema

En **Configuración → Copias de seguridad**, un administrador puede usar **Limpiar sistema** y confirmar escribiendo `LIMPIAR`. Se eliminan unidades, parqueaderos, vehículos, ciclos, inscripciones, sorteos, compatibilidades, auditoría, registros locales y copias internas. Se conservan todas las cuentas de usuario y la configuración vuelve a sus valores predeterminados. La aplicación se cierra; al abrirla de nuevo, inicie sesión con una de las cuentas conservadas. Los respaldos exportados manualmente fuera de la carpeta de NOVA-app no se eliminan.

## Plantillas

Las plantillas CSV están en `templates/`. Use UTF-8 y conserve los encabezados indicados en `templates/README.md`.
