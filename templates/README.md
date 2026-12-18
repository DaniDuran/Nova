# Plantillas CSV

Guarde los archivos como CSV UTF-8 y conserve los encabezados:

- `unidades.csv`: `torre,apartamento`.
- `participantes.csv`: `torre,apartamento,participa,discapacidad,tipo_residente`; use `SI` o `NO` para participación y discapacidad, y `PROPIETARIO` o `ARRENDATARIO` para el tipo de residente. La columna `tipo_residente` es opcional al importar archivos antiguos; si se omite, se toma como `PROPIETARIO`.
- `vehiculos.csv`: `torre,apartamento,placa,tipo_vehiculo,marca,modelo`; el tipo puede ser el código o el nombre del catálogo, y la unidad debe estar inscrita en el ciclo.
- `parqueaderos.csv`: `No. Parqueadero,Parqueadero,Zona,Observacion,Tamano`. El tipo puede ser `Vehiculo`, `Moto` o `Moto electrica`. Para Vehículo y Moto, `Tamano` debe ser `Pequeno` o `Grande`; para Moto electrica se usa la categoría eléctrica del catálogo y se deja vacío. La observación `Discapacitado` marca el cupo prioritario sin reemplazar su tamaño.

Las vistas de importación muestran una vista previa antes de guardar, omiten filas inválidas y permiten exportar los errores a otro CSV.
