# NOVA-app

Aplicación de escritorio local para administrar unidades residenciales, participantes, vehículos y parqueaderos, y ejecutar sorteos auditables en seis fases. NOVA-app guarda los datos en SQLite, trabaja sin Internet ni servidor y usa una interfaz Tkinter ligera.

## Funciones incluidas

- Panel de indicadores, unidades, inventario de parqueaderos y matriz de compatibilidad.
- Ciclos de sorteo, inscripción manual o por CSV, prioridad por discapacidad y múltiples vehículos por unidad.
- Eliminación administrativa de ciclos y sus resultados, con confirmación explícita y auditoría conservada.
- Limpieza de datos del sistema, conservando las cuentas de usuario y restableciendo la configuración.
- Importación con vista previa y reporte de filas inválidas; plantillas CSV en `templates/`.
- Configuración versionada de prioridades y cupos máximos por unidad.
- Intervalo configurable entre asignaciones del sorteo, con valor inicial de 4 segundos.
- Reapertura de inscripciones de ciclos cerrados antes de iniciar un sorteo.
- Sorteo reproducible con semilla, fotografía lógica y hash de entradas; animación por fases para propietarios y arrendatarios, revisión intermedia de resultados y distribución de cupos por categoría.
- Respaldo automático al iniciar el sorteo y antes de aplicar asignaciones; copia manual y restauración validada.
- Usuarios locales con perfiles, contraseñas derivadas con PBKDF2, auditoría y resultados históricos inmutables.
- Reportes CSV, XLSX y PDF generados sin dependencias externas en tiempo de ejecución.

La aprobación final verifica que los datos no hayan cambiado desde que se prepararon los resultados y aplica todas las asignaciones en una transacción SQLite. Un administrador puede autorizar repetir un sorteo pendiente o aprobado: el resultado anterior queda invalidado en el historial y se registra una nueva ejecución. Un sorteo ya ejecutado requiere un ciclo nuevo.

## Ejecutar desde el código fuente

En Windows 10/11 con Python 3.10 o posterior:

```powershell
python main.py
```

No se requieren paquetes de Python para ejecutar el código fuente. La base se crea en `%LOCALAPPDATA%\NOVA-app\data\nova_app.sqlite3`; el primer inicio solicita crear el administrador local.

## Instalador de Windows

La versión 0.1.21 agrega la revisión por etapa de propietarios y arrendatarios, distribución porcentual de cupos, botones circulares para iniciar la segunda etapa y finalizar con aprobación y asignación, y elimina avisos intermedios para arrendatarios. La versión 0.1.20 agrega el ocultamiento del menú lateral, una tabla configurable de ganadores recientes y una presentación del sorteo con balotas. La versión 0.1.19 permite editar el tipo de residente de un participante desde una ventana individual o cambiarlo en varias filas seleccionadas. La versión 0.1.18 pausa el sorteo al cambiar de pantalla y lo reanuda en el mismo punto; también permite borrado múltiple y protege los registros ligados al historial. El instalador se genera en `installer-output/NOVA-app-Setup-0.1.21.exe`. Instala la aplicación por usuario y conserva los datos fuera de la carpeta de instalación.

Para generar de nuevo el ejecutable y el instalador desde el código fuente, instale PyInstaller y, opcionalmente, Inno Setup 6, y ejecute:

```powershell
python -m pip install -r requirements-build.txt
.\build_windows.ps1
```

El ejecutable se genera en `dist/NOVA-app.exe`. La base de datos no se distribuye con el instalador; se inicializa en el primer inicio.

## Manuales y recuperación

- [Manual de usuario](docs/manual_usuario.md)
- [Instalación, actualizaciones y respaldo/restauración](docs/instalacion_respaldo.md)
- [Formato de plantillas CSV](templates/README.md)

## Arquitectura

```mermaid
flowchart LR
    V[Interfaz Tkinter] --> S[Servicios de dominio]
    S --> D[SQLite local]
    D --> DB[(Base de datos)]
    S --> R[Reportes CSV XLSX PDF]
```

El proyecto separa configuración, base de datos, servicios, vistas y reportes en `nova_app/`. SQLite activa claves foráneas y usa WAL para acceso local.

## Pruebas

```powershell
python -m unittest discover -s tests -v
```

La suite incluye 33 pruebas: importación de 1.970 unidades, validaciones CSV, duplicados, categorías y fases, compatibilidad, prioridades, límite por unidad, reproducibilidad, aprobación, repetición administrativa, respaldo, recuperación tras interrupción, inmutabilidad histórica y exportaciones.
