import { Aviso } from '../../core/aviso';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Fila, mensajeError, formatoMoneda } from '../../core/api';
import { fechaLocal } from '../../core/fechas';

interface Turno {
  id: number; apertura: string; cierre: string | null; inicial: string; efectivo_esperado: string;
  efectivo_contado: string | null; tarjeta_confirmada: string | null; transferencia_confirmada: string | null;
  nota: string | null; metodos: Partial<Record<string, string>>; movimientos: Fila[];
}

@Component({
  imports: [Aviso, FormsModule],
  templateUrl: './caja.html',
  styles: ['.cierre-campos { align-items: start; }'],
})
export class Caja {
  private readonly api = inject(Api);
  readonly turno = signal<Turno | null>(null);
  readonly historial = signal<Fila[]>([]);
  readonly detalle = signal<Turno | null>(null);
  readonly error = signal('');
  readonly aviso = signal('');
  readonly busy = signal(false);
  readonly formatoMoneda = formatoMoneda;
  readonly fechaLocal = fechaLocal;
  readonly number = Number;
  inicial: number | null = null;
  efectivo: number | null = null;
  tarjeta: number | null = null;
  transferencia: number | null = null;
  nota = '';
  movimiento = {tipo: 'Retiro de efectivo', importe: null as number | null, motivo: '', referencia: crypto.randomUUID()};

  constructor() { void this.cargar(); }

  async cargar() {
    try {
      const {activo, historial} = await this.api.get<{activo: Turno | null; historial: Fila[]}>('finanzas/caja');
      this.turno.set(activo);
      this.historial.set(historial);
      this.error.set('');
    } catch (error) { this.error.set(mensajeError(error)); }
  }

  abrir() {
    return this.mutate(() => this.api.post('finanzas/caja/abrir', {inicial: this.inicial}), 'Turno abierto.');
  }

  ajustar(id: number) {
    return this.mutate(async () => {
      await this.api.post('finanzas/caja/' + id + '/movimientos', this.movimiento);
      this.movimiento = {tipo: 'Retiro de efectivo', importe: null, motivo: '', referencia: crypto.randomUUID()};
    }, 'Movimiento registrado.');
  }

  hayDiferencia(turno: Turno): boolean {
    return this.diferenciaEnCentavos(this.efectivo, turno.efectivo_esperado) !== 0
      || this.diferenciaEnCentavos(this.tarjeta, turno.metodos['Tarjeta']) !== 0
      || this.diferenciaEnCentavos(this.transferencia, turno.metodos['Transferencia']) !== 0;
  }

  comparacion(contado: number, esperado: string | undefined): string {
    const diferencia = this.diferenciaEnCentavos(contado, esperado);
    if (diferencia === 0) return 'Coincide con el sistema';
    return `${diferencia < 0 ? 'Faltan' : 'Sobran'} ${formatoMoneda(Math.abs(diferencia) / 100)}`;
  }

  private diferenciaEnCentavos(contado: number | null, esperado: string | undefined): number {
    return contado === null ? 0 : Math.round(contado * 100) - Math.round(Number(esperado ?? 0) * 100);
  }

  cerrar(turno: Turno) {
    return this.mutate(async () => {
      const {efectivo, tarjeta, transferencia, nota} = this;
      this.detalle.set(await this.api.post<Turno>('finanzas/caja/' + turno.id + '/cerrar', {
        efectivo, tarjeta, transferencia, nota, ultimo_movimiento: turno.movimientos.at(-1)?.['id'] ?? 0,
      }));
      this.efectivo = this.tarjeta = this.transferencia = this.inicial = null;
      this.nota = '';
    }, 'Turno cerrado.');
  }

  async ver(id: number) {
    try { this.detalle.set(await this.api.get<Turno>('finanzas/caja/' + id)); }
    catch (error) { this.error.set(mensajeError(error)); }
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
