import { Aviso } from '../../core/aviso';
import { Paginador } from '../../core/paginador';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, mensajeError, formatoMoneda } from '../../core/api';
import { fechaLocal } from '../../core/fechas';

interface Gasto {
  id: number;
  concepto: string;
  categoria: string;
  importe: string;
  fecha: string;
  anulado: boolean;
}

interface Resumen {
  desde: string;
  hasta: string;
  ingresos: string;
  egresos: string;
  compras: string;
  gastos: Gasto[];
  pagos: { metodo: string; cantidad: number; importe: string }[];
}

@Component({
  imports: [Aviso, Paginador, FormsModule],
  templateUrl: './finanzas.html',
})
export class Finanzas {
  private readonly api = inject(Api);
  readonly resumen = signal<Resumen | null>(null);
  readonly error = signal('');
  readonly ocupado = signal(false);
  readonly formatoMoneda = formatoMoneda;
  readonly fechaLocal = fechaLocal;
  desde = '';
  hasta = '';
  edicion: Gasto | null = null;

  constructor() { void this.cargar(); }

  async cargar() {
    this.error.set('');
    const filtros = new URLSearchParams();
    if (this.desde) filtros.set('desde', this.desde);
    if (this.hasta) filtros.set('hasta', this.hasta);
    try {
      const datos = await this.api.get<Resumen>('finanzas?' + filtros);
      this.desde = datos.desde;
      this.hasta = datos.hasta;
      this.resumen.set(datos);
    } catch (error) {
      this.error.set(mensajeError(error));
    }
  }

  nuevo() {
    this.edicion = {id: 0, concepto: '', categoria: '', importe: '', fecha: this.hasta, anulado: false};
  }

  async guardar() {
    const gasto = this.edicion;
    if (!gasto || this.ocupado()) return;
    await this.cambiar(async () => {
      if (gasto.id) await this.api.put('finanzas/gastos/' + gasto.id, gasto);
      else await this.api.post('finanzas/gastos', gasto);
      this.edicion = null;
    });
  }

  async anular(gasto: Gasto) {
    if (!this.ocupado() && window.confirm('¿Anular el gasto «' + gasto.concepto + '»?')) {
      await this.cambiar(() => this.api.post('finanzas/gastos/' + gasto.id + '/anular', {}));
    }
  }

  private async cambiar(operacion: () => Promise<unknown>) {
    this.ocupado.set(true);
    try {
      await operacion();
      await this.cargar();
    } catch (error) {
      this.error.set(mensajeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
