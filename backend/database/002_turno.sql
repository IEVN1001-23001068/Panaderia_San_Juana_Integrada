CREATE TABLE IF NOT EXISTS ajustes_pan (
    movimiento_id INT PRIMARY KEY, usuario_id INT NOT NULL, motivo VARCHAR(160) NOT NULL,
    existencia_anterior INT NOT NULL, existencia_nueva INT NOT NULL,
    FOREIGN KEY (movimiento_id) REFERENCES movimientos_producto(id),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS entregas_compra (
    id INT PRIMARY KEY AUTO_INCREMENT, compra_id INT NOT NULL, usuario_id INT NOT NULL,
    referencia CHAR(36) UNIQUE, creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (compra_id) REFERENCES compras(id), FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS lotes_recepcion (
    entrega_id INT NOT NULL, detalle_id INT NOT NULL, lote_id INT NOT NULL UNIQUE,
    cantidad DECIMAL(12,3) NOT NULL, PRIMARY KEY (entrega_id,detalle_id),
    FOREIGN KEY (entrega_id) REFERENCES entregas_compra(id),
    FOREIGN KEY (detalle_id) REFERENCES compra_detalles(id),
    FOREIGN KEY (lote_id) REFERENCES lotes_ingrediente(id)
);
CREATE TABLE IF NOT EXISTS agenda_recoleccion (
    id INT PRIMARY KEY, apertura TIME NOT NULL, cierre TIME NOT NULL,
    primera_tanda_hasta TIME NOT NULL, corte TIME NOT NULL,
    dias_primera_tanda INT NOT NULL, cupo_hora INT NOT NULL
);
INSERT IGNORE INTO agenda_recoleccion VALUES (1,'08:00','18:00','12:00','16:00',0,20);
CREATE TABLE IF NOT EXISTS cierres_recoleccion (
    fecha DATE PRIMARY KEY, motivo VARCHAR(160) NOT NULL
);
CREATE TABLE IF NOT EXISTS incidencias_pedido (
    id INT PRIMARY KEY AUTO_INCREMENT, pedido_id INT NOT NULL, usuario_id INT NOT NULL,
    tipo VARCHAR(24) NOT NULL, motivo VARCHAR(160) NOT NULL,
    retiro_anterior DATETIME, retiro_nuevo DATETIME,
    referencia VARCHAR(100), creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pedido_id) REFERENCES pedidos(id), FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS devoluciones_pedido (
    pedido_id INT NOT NULL, concepto VARCHAR(12) NOT NULL, metodo VARCHAR(24) NOT NULL,
    importe DECIMAL(12,2) NOT NULL, creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (pedido_id,concepto), FOREIGN KEY (pedido_id) REFERENCES pedidos(id)
);
CREATE TABLE IF NOT EXISTS turnos_caja (
    id INT PRIMARY KEY AUTO_INCREMENT, apertura DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cierre DATETIME, inicial DECIMAL(12,2) NOT NULL, efectivo_contado DECIMAL(12,2),
    tarjeta_confirmada DECIMAL(12,2), transferencia_confirmada DECIMAL(12,2),
    abre_id INT NOT NULL, cierra_id INT, nota VARCHAR(160),
    FOREIGN KEY (abre_id) REFERENCES usuarios(id), FOREIGN KEY (cierra_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS caja_activa (
    id INT PRIMARY KEY, turno_id INT, FOREIGN KEY (turno_id) REFERENCES turnos_caja(id)
);
INSERT IGNORE INTO caja_activa VALUES (1,NULL);
CREATE TABLE IF NOT EXISTS movimientos_caja (
    id INT PRIMARY KEY AUTO_INCREMENT, turno_id INT NOT NULL, pedido_id INT, usuario_id INT,
    metodo VARCHAR(24) NOT NULL, concepto VARCHAR(24) NOT NULL, importe DECIMAL(12,2) NOT NULL,
    motivo VARCHAR(160), referencia CHAR(36) UNIQUE, creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (turno_id) REFERENCES turnos_caja(id), FOREIGN KEY (pedido_id) REFERENCES pedidos(id),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS capacidad_recoleccion (
    id INT PRIMARY KEY, piezas_dia INT NOT NULL
);
INSERT IGNORE INTO capacidad_recoleccion VALUES (1,1000);
