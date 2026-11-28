# Iniciar San Juana en Windows

1. Instala Python 3.11 o posterior con el lanzador `py`, e instala e inicia MySQL Server 8. Ten a mano el puerto de MySQL (normalmente 3306) y una cuenta local con permisos para crear bases y usuarios, por ejemplo `root`.
2. Extrae todo el ZIP. Abre la carpeta `Panaderia_San_Juana_Integrada` en el Explorador. Escribe `powershell` en la barra de direcciones y pulsa Enter.
3. En PowerShell ejecuta `py -3 .\iniciar-windows.py`. Si tu instalación usa `python` y ese comando informa una versión de Python 3.11 o posterior, también puedes ejecutar `python .\iniciar-windows.py`.
4. La primera ejecución descarga las dependencias de Python, solicita las credenciales de MySQL y crea una base nueva con datos de prueba. Cuando aparezca la dirección de la aplicación, abre http://127.0.0.1:5003/. La web Angular ya viene compilada.
5. Para entrar como administrador, abre http://127.0.0.1:5003/acceso. Usa `admin@sanjuana.test` y la contraseña generada en `.local\acceso-demo.txt`, dentro de la carpeta extraída.

Mantén PowerShell abierto durante las pruebas. Para detener la app, pulsa Ctrl+C. Para volver a iniciarla, inicia MySQL y ejecuta el mismo comando desde la misma carpeta. El iniciador reutiliza la base guardada en `.local\windows.json`.

Si la conexión a MySQL falla, comprueba que el servicio esté iniciado y que el puerto y la contraseña coincidan con tu instalación. Si el puerto 5003 está ocupado, cierra la otra instancia de San Juana antes de intentar de nuevo.
