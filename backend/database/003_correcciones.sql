CREATE TABLE IF NOT EXISTS interrupciones_tanda (
    tanda_id INT PRIMARY KEY, usuario_id INT NOT NULL, motivo VARCHAR(160) NOT NULL,
    creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (tanda_id) REFERENCES tandas(id), FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS insumos_interrumpidos (
    tanda_id INT NOT NULL, ingrediente_id INT NOT NULL, cantidad DECIMAL(12,3) NOT NULL,
    PRIMARY KEY (tanda_id,ingrediente_id),
    FOREIGN KEY (tanda_id) REFERENCES interrupciones_tanda(tanda_id),
    FOREIGN KEY (ingrediente_id) REFERENCES ingredientes(id)
);
CREATE TABLE IF NOT EXISTS correcciones_venta (
    id INT PRIMARY KEY AUTO_INCREMENT, pedido_id INT NOT NULL, usuario_id INT NOT NULL,
    tipo VARCHAR(24) NOT NULL, motivo VARCHAR(160) NOT NULL, referencia CHAR(36) NOT NULL UNIQUE,
    huella CHAR(64) NOT NULL, costo_recuperado DECIMAL(16,2) NOT NULL DEFAULT 0,
    creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pedido_id) REFERENCES pedidos(id), FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS partidas_correccion_venta (
    correccion_id INT NOT NULL, producto_id INT NOT NULL, piezas INT NOT NULL, reintegradas INT NOT NULL,
    PRIMARY KEY (correccion_id,producto_id), FOREIGN KEY (correccion_id) REFERENCES correcciones_venta(id),
    FOREIGN KEY (producto_id) REFERENCES productos(id)
);
CREATE TABLE IF NOT EXISTS importes_correccion_venta (
    correccion_id INT NOT NULL, concepto VARCHAR(12) NOT NULL, metodo VARCHAR(24) NOT NULL,
    importe DECIMAL(12,2) NOT NULL, PRIMARY KEY (correccion_id,concepto,metodo),
    FOREIGN KEY (correccion_id) REFERENCES correcciones_venta(id)
);
DELETE r FROM reservas_producto r JOIN pedidos p ON p.id=r.pedido_id
    WHERE p.estado='Confirmado' AND p.retiro>=CURRENT_DATE+INTERVAL 1 DAY;
