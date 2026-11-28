# Desarrollo de Panadería San Juana

## Punto de partida

El área de trabajo contenía la presentación y el estudio comercial. Las carpetas Angular y Flask encontradas corresponden a prácticas de los parciales. El prototipo de Google Sites entrega un documento HTML incrustado con JavaScript que guarda su estado con `localStorage`. Esa evidencia corresponde a la versión publicada del prototipo. El equipo autorizó una implementación local nueva, en una carpeta independiente.

El contexto maestro V3 y las capturas del 20 de noviembre de 2026 se usaron como especificación de referencia. La guía del profesor añade los 12 puntos comerciales, el panel, PWA y dos módulos Flutter. La entrega comercial adjunta ya incluye los 12 apartados. La demo usa el catálogo vigente, recolección en León, inventario compartido y tres modalidades dentro de Ventas y pedidos.

## Mapa de la aplicación

| Módulo | API | Tablas principales | Vista Angular | Roles | Evidencia prevista |
| --- | --- | --- | --- | --- | --- |
| 1. Ingredientes e inventario | /api/ingredientes | ingredientes, lotes_ingrediente, movimientos_ingrediente | Inventario | Admin, lectura panadero | Alerta, recepción y consumo |
| 2. Recetas y simulador | /api/recetas | recetas, receta_ingredientes | Recetas | Admin, lectura panadero | Tandas completas y excedente |
| 3. Proveedores | /api/proveedores | proveedores | Catálogo interno | Admin | Alta y edición |
| 4. Productos | /api/productos | productos, reservas_producto | Catálogo interno y tienda | Público en catálogo, admin edita | Precios, existencias disponibles |
| 5. Análisis de costos | /api/costos | recetas, receta_ingredientes, ingredientes | Costos | Admin | Costo por pieza y margen |
| 6. Clientes | /api/clientes | clientes, pedidos | Catálogo interno | Admin, vendedor | Alta, edición y recuento de pedidos |
| 7. Ventas y pedidos | /api/pedidos | pedidos, pedido_detalles, reservas_producto, pagos, historial_pedido | Ventas, tienda y seguimiento | Admin, vendedor, cliente con cuenta en tienda | Mínimos, POS y recolección |
| 8. Producción | /api/produccion | tandas, lotes_ingrediente, movimientos_producto | Operaciones | Admin, panadero | Consumo no caducado y merma |
| 9. Compras y abastecimiento | /api/compras | compras, compra_detalles, lotes_ingrediente | Operaciones | Admin | Recepción única |
| 10. Panel administrativo | /api/panel | Consultas sobre los módulos | Panel | Admin | Tarjetas con filtros |
| Cuentas internas | /api/usuarios, /api/sesion | roles, usuarios, sesiones | Acceso y cuentas | Admin gestiona | 401/403 y revocación |

Los componentes consumen la API mediante un servicio central con Angular HttpClient. Flask registra Blueprints y aplica permisos en el servidor. Los ejercicios de Cinépolis y Héroes orientan formularios y filtros. `segundoparcialAngular/src/app/app.config.ts` y `maestroapi.service.ts` orientan la integración HTTP tipada. El `app.py` de IntroFlask orienta Blueprints y la configuración central de CORS. Los pedidos de Pizzería Alfredo orientan la relación cabecera-detalle y la reversión de la transacción. Se usa una base MySQL nueva con consultas parametrizadas y bloqueos transaccionales.

## Alcance comercial de la primera versión

La tienda requiere una cuenta de cliente y cada pedido genera un folio disponible en Mi cuenta. Menudeo requiere al menos $250 y mayoreo $1,000. La confirmación reserva únicamente piezas disponibles. Si faltan piezas, el personal programa y completa las tandas correspondientes antes de confirmar. Los descuentos se mantienen desactivados hasta aprobar su base y autorización, en especial el umbral del 8 %. Los cobros registran el pago total en efectivo al entregar o vender. Las recetas y existencias iniciales son datos de demostración.

El diseño usa permisos por rol en Flask, una tabla de sesiones y una columna de descuento congelada. El esquema de la primera versión no reproduce literalmente las 23 tablas propuestas. Quedan por ampliar los permisos granulares, descuentos autorizados, asignaciones de tandas a pedidos, capacidad del horno por fecha, historial de ajustes manuales, incidencias, anticipos y recurrencia. Flutter, despliegue y validación formal con usuarios reales quedan para etapas posteriores.

## Verificación local

El 20 de noviembre de 2026 la compilación de Angular y las cinco pruebas de integración con MySQL finalizaron correctamente. En Brave se recorrieron la tienda y los diez módulos. Se verificaron el formulario de acceso, el filtro de ingredientes bajos y la simulación de ocho donas con una tanda completa. Con una base separada de pruebas se verificaron el registro de solicitudes, los cambios de estado hasta la entrega, el cobro de una pieza en mostrador, la recepción de una compra y una tanda con diez piezas aceptadas y dos de merma. También se comprobó la carga de la interfaz sin conexión y que el navegador no reportó errores de instalabilidad de la PWA.
