# NOVA-app · Instalación, actualización y recuperación

## Instalar en Windows

Ejecute `installer-output\NOVA-app-Setup-0.1.19.exe`. El instalador funciona por usuario, ofrece un acceso directo al escritorio y permite iniciar NOVA-app al terminar. No se requiere instalar Python, SQLite ni dependencias. En el primer inicio se crea la cuenta de administrador.

La aplicación está preparada para Windows 10 y Windows 11. Los datos quedan fuera de la carpeta de instalación, en `%LOCALAPPDATA%\NOVA-app\data`, y se conservan al actualizar o desinstalar el programa.

## Ejecutar desde el código fuente

En un equipo de desarrollo con Python 3.10 o posterior:

```powershell
python main.py
```

Tkinter, SQLite y los exportadores CSV/XLSX/PDF usan la biblioteca estándar de Python. La aplicación no necesita conexión a Internet ni un servidor.

## Generar el ejecutable y el instalador

Instale PyInstaller en el equipo de construcción y ejecute:

```powershell
python -m pip install -r requirements-build.txt
.\build_windows.ps1
```

El ejecutable autocontenido queda en `dist\NOVA-app.exe`. Si Inno Setup 6 está instalado, el script genera `installer-output\NOVA-app-Setup-0.1.19.exe`. La base de datos no se distribuye; NOVA-app crea una base local en el primer inicio.

## Actualizar

1. Cree una copia desde **Configuración → Crear copia**.
2. Cierre NOVA-app.
3. Ejecute el instalador de la nueva versión sobre la instalación existente.
4. Inicie la aplicación y compruebe el panel, las unidades y el inventario.

El instalador conserva el mismo identificador de aplicación y reutiliza la carpeta previa; reemplaza los archivos del programa. La base de datos está en `%LOCALAPPDATA%\NOVA-app\data`, fuera de esa carpeta, y permanece intacta durante una reinstalación o actualización. La versión activa se muestra al pie de la ventana.

## Restaurar

Use **Configuración → Restaurar copia**, seleccione una base `.sqlite3` válida y confirme. NOVA-app comprueba la integridad y las relaciones, guarda el estado actual en `backups\previo_restauracion_*.sqlite3`, restaura el archivo seleccionado y solicita iniciar sesión de nuevo.

Si Windows no permite escribir en la carpeta de datos, cierre NOVA-app y compruebe los permisos del usuario sobre `%LOCALAPPDATA%\NOVA-app`.

## Ubicación de los archivos locales

- Base de datos, usuarios y configuración: `%LOCALAPPDATA%\NOVA-app\data\nova_app.sqlite3`.
- Respaldos automáticos previos al sorteo y su ejecución: `%LOCALAPPDATA%\NOVA-app\data\backups`.
- Copias manuales: la ruta elegida por el operador.

Las reglas de asignación y las cuentas locales forman parte de SQLite; el respaldo de la base incluye la configuración necesaria para recuperar el sistema.
