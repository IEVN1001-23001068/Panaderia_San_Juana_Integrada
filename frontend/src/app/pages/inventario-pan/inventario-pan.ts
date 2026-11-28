import { Aviso } from '../../core/aviso';
import { Paginador } from '../../core/paginador';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, mensajeError } from '../../core/api';
import { fechaLocal } from '../../core/fechas';

interface Existencia { id: number; nombre: string; existencias: number; disponible: number }
interface Movimiento { id: number; nombre: string; piezas: number; creado: string; origen: string; motivo: string | null; usuario: string | null }

@Component({
  imports: [Aviso, Paginador, FormsModule],
  templateUrl: './inventario-pan.html',
})
export class InventarioPan {
  private readonly api = inject(Api);
  readonly existencias = signal<Existencia[]>([]);
  readonly movimientos = signal<Movimiento[]>([]);
  readonly error = signal('');
  readonly aviso = signal('');
  readonly ocupado = signal(false);
  readonly puedeAgregar = this.api.account()?.rol === 'Administrador';
  entrada: {producto: number | null; piezas: number | null; referencia: string} | null = null;

  ajuste: {pan: Existencia; existencia: number | null; motivo: string; referencia: string} | null = null;

  readonly fechaLocal = fechaLocal;
  producto: number | null = null;

  constructor() {
    void this.cargarExistencias();
    void this.cargarMovimientos(null);
  }

  async cargarExistencias() {
    try {
      this.existencias.set(await this.api.list<Existencia>('inventario-pan'));
    } catch (error) {
      this.error.set(mensajeError(error));
    }
  }

  abrirEntrada() {
    this.error.set('');
    this.aviso.set('');
    this.ajuste = null;
    this.entrada = {producto:null, piezas:null, referencia:crypto.randomUUID()};
  }

  async guardarEntrada() {
    const entrada = this.entrada;
    if (!entrada?.producto || !entrada.piezas || this.ocupado()) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      await this.api.post('inventario-pan/' + entrada.producto + '/entradas',
        {piezas:entrada.piezas, referencia:entrada.referencia});
      this.entrada = null;
      await this.cargarMovimientos(entrada.producto);
      await this.cargarExistencias();
      this.aviso.set('Piezas agregadas a las existencias de tienda.');
    } catch (error) {
      this.error.set(mensajeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  abrirAjuste(pan: Existencia) {
    this.entrada = null;
    this.error.set('');
    this.aviso.set('');
    this.ajuste = {pan, existencia: pan.existencias, motivo: '', referencia: crypto.randomUUID()};
  }

  async guardarAjuste() {
    const ajuste = this.ajuste;
    if (!ajuste || ajuste.existencia === null || this.ocupado()) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      await this.api.post('inventario-pan/' + ajuste.pan.id + '/ajuste', {
        anterior: ajuste.pan.existencias, existencia: ajuste.existencia, motivo: ajuste.motivo,
        referencia: ajuste.referencia,
      });
      this.ajuste = null;
      await this.cargarMovimientos(ajuste.pan.id);
      await this.cargarExistencias();
      this.aviso.set('Conteo de pan actualizado.');
    } catch (error) { this.error.set(mensajeError(error)); }
    finally { this.ocupado.set(false); }
  }

  async cargarMovimientos(producto: number | null) {
    this.producto = producto;
    this.error.set('');
    const filtro = producto === null ? '' : '?producto=' + producto;
    try {
      const datos = await this.api.list<Movimiento>('inventario-pan/movimientos' + filtro);
      if (this.producto === producto) this.movimientos.set(datos);
    } catch (error) {
      this.error.set(mensajeError(error));
    }
  }
}
