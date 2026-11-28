import { Aviso } from '../../core/aviso';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Fila, mensajeError } from '../../core/api';
import { fechaLocal } from '../../core/fechas';

interface Horario {
  apertura: string; cierre: string; primera_tanda_hasta: string; corte: string;
  dias_primera_tanda: number; cupo_hora: number; piezas_dia: number;
}

@Component({ imports: [Aviso, FormsModule], templateUrl: './agenda.html' })
export class Agenda {
  private readonly api = inject(Api);
  readonly horario = signal<Horario | null>(null);
  readonly cierres = signal<Fila[]>([]);
  readonly error = signal('');
  readonly aviso = signal('');
  readonly busy = signal(false);
  readonly fechaLocal = fechaLocal;
  fecha = '';
  motivo = '';

  constructor() { void this.cargar(); }

  private async cargar() {
    try {
      const data = await this.api.get<{horario: Horario; cierres: Fila[]}>('pedidos/agenda');
      this.horario.set(data.horario);
      this.cierres.set(data.cierres);
    } catch (error) { this.error.set(mensajeError(error)); }
  }

  async guardar() {
    const horario = this.horario();
    if (horario) await this.mutate(() => this.api.put('pedidos/agenda', horario), 'Horario guardado.');
  }

  cerrar() {
    return this.mutate(async () => {
      await this.api.post('pedidos/agenda/cierres', {fecha: this.fecha, motivo: this.motivo});
      this.fecha = this.motivo = '';
    }, 'Fecha cerrada.');
  }

  reabrir(fecha: unknown) {
    return this.mutate(() => this.api.post('pedidos/agenda/reabrir', {fecha}), 'Fecha reabierta.');
  }

  private async mutate(action: () => Promise<unknown>, notice: string) {
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set('');
    this.aviso.set('');
    try { await action(); this.aviso.set(notice); await this.cargar(); }
    catch (error) { this.error.set(mensajeError(error)); }
    finally { this.busy.set(false); }
  }
}
