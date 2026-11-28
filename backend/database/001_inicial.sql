CREATE TABLE IF NOT EXISTS roles (
    nombre VARCHAR(24) PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS usuarios (
    id INT PRIMARY KEY AUTO_INCREMENT, nombre VARCHAR(120) NOT NULL,
    correo VARCHAR(160) NOT NULL UNIQUE, clave VARCHAR(255) NOT NULL,
    rol VARCHAR(24) NOT NULL, activo BOOLEAN NOT NULL DEFAULT TRUE, FOREIGN KEY (rol) REFERENCES roles(nombre)
);
CREATE TABLE IF NOT EXISTS sesiones (
    token CHAR(64) PRIMARY KEY, usuario_id INT NOT NULL,
    expira DATETIME NOT NULL, INDEX (expira), FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS proveedores (
    id INT PRIMARY KEY AUTO_INCREMENT, nombre VARCHAR(120) NOT NULL,
    contacto VARCHAR(160) NOT NULL, telefono VARCHAR(32) NOT NULL, insumos VARCHAR(255) NOT NULL
);
CREATE TABLE IF NOT EXISTS clientes (
    id INT PRIMARY KEY AUTO_INCREMENT, nombre VARCHAR(120) NOT NULL,
    contacto VARCHAR(160) NOT NULL, tipo ENUM('Particular','Empresa') NOT NULL
);
CREATE TABLE IF NOT EXISTS ingredientes (
    id INT PRIMARY KEY AUTO_INCREMENT, nombre VARCHAR(120) NOT NULL UNIQUE,
    unidad ENUM('kg','L','pza') NOT NULL, minimo DECIMAL(12,3) NOT NULL,
    costo DECIMAL(12,2) NOT NULL, CHECK (minimo >= 0 AND costo >= 0)
);
CREATE TABLE IF NOT EXISTS lotes_ingrediente (
    id INT PRIMARY KEY AUTO_INCREMENT, ingrediente_id INT NOT NULL,
    saldo DECIMAL(12,3) NOT NULL, caducidad DATE NOT NULL,
    CHECK (saldo >= 0), INDEX (ingrediente_id, caducidad), FOREIGN KEY (ingrediente_id) REFERENCES ingredientes(id)
);
CREATE TABLE IF NOT EXISTS movimientos_ingrediente (
    id INT PRIMARY KEY AUTO_INCREMENT, lote_id INT NOT NULL,
    cantidad DECIMAL(12,3) NOT NULL, evento VARCHAR(100) NOT NULL UNIQUE,
    creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (lote_id) REFERENCES lotes_ingrediente(id)
);
CREATE TABLE IF NOT EXISTS productos (
    id INT PRIMARY KEY AUTO_INCREMENT, nombre VARCHAR(120) NOT NULL UNIQUE,
    descripcion VARCHAR(255) NOT NULL, precio DECIMAL(12,2) NOT NULL,
    existencias INT NOT NULL DEFAULT 0, activo BOOLEAN NOT NULL DEFAULT TRUE,
    CHECK (precio > 0 AND existencias >= 0)
);
CREATE TABLE IF NOT EXISTS recetas (
    id INT PRIMARY KEY AUTO_INCREMENT, producto_id INT NOT NULL,
    version INT NOT NULL, rendimiento INT NOT NULL, indirectos DECIMAL(12,2) NOT NULL,
    UNIQUE (producto_id, version), CHECK (rendimiento > 0 AND indirectos >= 0), FOREIGN KEY (producto_id) REFERENCES productos(id)
);
CREATE TABLE IF NOT EXISTS receta_ingredientes (
    receta_id INT NOT NULL, ingrediente_id INT NOT NULL,
    cantidad DECIMAL(12,3) NOT NULL, PRIMARY KEY (receta_id, ingrediente_id), CHECK (cantidad > 0), FOREIGN KEY (receta_id) REFERENCES recetas(id), FOREIGN KEY (ingrediente_id) REFERENCES ingredientes(id)
);
CREATE TABLE IF NOT EXISTS compras (
    id INT PRIMARY KEY AUTO_INCREMENT, proveedor_id INT NOT NULL,
    estado ENUM('Pendiente','Recibida') NOT NULL DEFAULT 'Pendiente',
    creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (proveedor_id) REFERENCES proveedores(id)
);
CREATE TABLE IF NOT EXISTS compra_detalles (
    id INT PRIMARY KEY AUTO_INCREMENT, compra_id INT NOT NULL,
    ingrediente_id INT NOT NULL, cantidad DECIMAL(12,3) NOT NULL,
    caducidad DATE NOT NULL, costo DECIMAL(12,2) NOT NULL, CHECK (cantidad > 0 AND costo >= 0),
    UNIQUE (compra_id, ingrediente_id), FOREIGN KEY (compra_id) REFERENCES compras(id), FOREIGN KEY (ingrediente_id) REFERENCES ingredientes(id)
);
CREATE TABLE IF NOT EXISTS tandas (
    id INT PRIMARY KEY AUTO_INCREMENT, receta_id INT NOT NULL,
    cantidad INT NOT NULL, programada DATE NOT NULL,
    estado ENUM('Programada','En proceso','Completada','Interrumpida') NOT NULL DEFAULT 'Programada',
    merma INT NOT NULL DEFAULT 0, aceptadas INT NOT NULL DEFAULT 0,
    responsable INT NOT NULL,
    CHECK (cantidad > 0 AND merma >= 0 AND aceptadas >= 0), FOREIGN KEY (receta_id) REFERENCES recetas(id), FOREIGN KEY (responsable) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS pedidos (
    id INT PRIMARY KEY AUTO_INCREMENT, folio VARCHAR(20) NOT NULL UNIQUE,
    cliente_id INT, modalidad ENUM('Mostrador','Menudeo','Mayoreo') NOT NULL,
    estado ENUM('Solicitado','Pendiente de producción','Confirmado','Listo','Entregado','Cancelado') NOT NULL,
    total DECIMAL(12,2) NOT NULL, descuento DECIMAL(12,2) NOT NULL DEFAULT 0,
    retiro DATETIME, referencia CHAR(36) UNIQUE, operador_id INT, creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (cliente_id) REFERENCES clientes(id), FOREIGN KEY (operador_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS pedido_detalles (
    pedido_id INT NOT NULL, producto_id INT NOT NULL,
    nombre VARCHAR(120) NOT NULL, piezas INT NOT NULL, precio DECIMAL(12,2) NOT NULL,
    PRIMARY KEY (pedido_id, producto_id), CHECK (piezas > 0 AND precio > 0), FOREIGN KEY (pedido_id) REFERENCES pedidos(id), FOREIGN KEY (producto_id) REFERENCES productos(id)
);
CREATE TABLE IF NOT EXISTS reservas_producto (
    pedido_id INT NOT NULL, producto_id INT NOT NULL,
    piezas INT NOT NULL, PRIMARY KEY (pedido_id, producto_id), CHECK (piezas > 0), FOREIGN KEY (pedido_id) REFERENCES pedidos(id), FOREIGN KEY (producto_id) REFERENCES productos(id)
);
CREATE TABLE IF NOT EXISTS pagos (
    pedido_id INT PRIMARY KEY, importe DECIMAL(12,2) NOT NULL,
    metodo VARCHAR(24) NOT NULL, creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (pedido_id) REFERENCES pedidos(id)
);
CREATE TABLE IF NOT EXISTS historial_pedido (
    id INT PRIMARY KEY AUTO_INCREMENT, pedido_id INT NOT NULL,
    estado VARCHAR(24) NOT NULL, usuario_id INT,
    creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (pedido_id) REFERENCES pedidos(id), FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS movimientos_producto (
    id INT PRIMARY KEY AUTO_INCREMENT, producto_id INT NOT NULL,
    piezas INT NOT NULL, evento VARCHAR(100) NOT NULL UNIQUE,
    creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (producto_id) REFERENCES productos(id)
);
CREATE TABLE IF NOT EXISTS semillas (
    nombre VARCHAR(50) PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS cuentas_clientes (
    cliente_id INT PRIMARY KEY, correo VARCHAR(160) NOT NULL UNIQUE, clave VARCHAR(255) NOT NULL,
    FOREIGN KEY (cliente_id) REFERENCES clientes(id)
);
CREATE TABLE IF NOT EXISTS sesiones_clientes (
    token CHAR(64) PRIMARY KEY, cliente_id INT NOT NULL, expira DATETIME NOT NULL,
    FOREIGN KEY (cliente_id) REFERENCES cuentas_clientes(cliente_id), INDEX (expira)
);
CREATE TABLE IF NOT EXISTS gastos (
    id INT PRIMARY KEY AUTO_INCREMENT,
    concepto VARCHAR(160) NOT NULL,
    categoria VARCHAR(70) NOT NULL,
    importe DECIMAL(12,2) NOT NULL,
    fecha DATE NOT NULL,
    anulado BOOLEAN NOT NULL DEFAULT FALSE,
    INDEX (fecha), CHECK (importe > 0)
);
CREATE TABLE IF NOT EXISTS anticipos (
    pedido_id INT PRIMARY KEY,
    importe DECIMAL(12,2) NOT NULL,
    metodo VARCHAR(24) NOT NULL,
    creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pedido_id) REFERENCES pedidos(id)
);
CREATE TABLE IF NOT EXISTS cliente_duplicado (
    cliente_id INT PRIMARY KEY,
    canonico_id INT NOT NULL,
    FOREIGN KEY (cliente_id) REFERENCES clientes(id),
    FOREIGN KEY (canonico_id) REFERENCES clientes(id)
);
CREATE TABLE IF NOT EXISTS presentaciones_compra (
    detalle_id INT PRIMARY KEY,
    cajas INT NOT NULL,
    unidades_por_caja DECIMAL(12,3) NOT NULL,
    costo_caja DECIMAL(12,2) NOT NULL,
    FOREIGN KEY (detalle_id) REFERENCES compra_detalles(id)
);
CREATE TABLE IF NOT EXISTS pagos_simulados_web (
    pedido_id INT PRIMARY KEY,
    tarjeta VARCHAR(16) NOT NULL,
    FOREIGN KEY (pedido_id) REFERENCES pedidos(id)
);
CREATE TABLE IF NOT EXISTS costos_entrega (
    pedido_id INT PRIMARY KEY,
    costo_estimado DECIMAL(16,2),
    FOREIGN KEY (pedido_id) REFERENCES pedidos(id)
);
CREATE TABLE IF NOT EXISTS correcciones_compra (
    id INT PRIMARY KEY AUTO_INCREMENT,
    detalle_id INT NOT NULL,
    usuario_id INT NOT NULL,
    motivo VARCHAR(160) NOT NULL,
    costo_anterior DECIMAL(12,2) NOT NULL,
    costo_nuevo DECIMAL(12,2) NOT NULL,
    creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (detalle_id) REFERENCES compra_detalles(id),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);
UPDATE pagos p JOIN pagos_simulados_web s ON s.pedido_id=p.pedido_id
    JOIN pedidos o ON o.id=p.pedido_id SET p.metodo='Tarjeta simulada'
    WHERE p.metodo='Simulado' AND o.modalidad='Mostrador';
UPDATE anticipos a JOIN pagos_simulados_web s ON s.pedido_id=a.pedido_id
    SET a.metodo='Tarjeta simulada' WHERE a.metodo='Simulado';
