import { Aviso } from '../../core/aviso';
import { Paginador } from '../../core/paginador';
import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { LucideAngularModule } from 'lucide-angular';
import { Api, Pedido, Producto, Comprobante, Fila, formatoMoneda, mensajeError } from '../../core/api';
import { fechaLocal } from '../../core/fechas';

const relojLeon = new Intl.DateTimeFormat('sv-SE', {
  dateStyle: 'short', timeStyle: 'medium', timeZone: 'America/Mexico_City',
});

interface Correccion {
  id: number; tipo: string; motivo: string; usuario: string; creado: string; neto: string;
  importes: Fila[]; partidas: Fila[];
}
interface Cobro { concepto: string; metodo: string; importe: string }
interface Partida { producto_id: number; nombre: string; precio: string; disponibles: number }
interface DatosCorreccion { historial: Correccion[]; partidas: Partida[]; cobros: Cobro[] }
interface EdicionCorreccion {
  id: number; referencia: string; tipo: 'Anulación' | 'Devolución' | 'Método de pago';
  motivo: string; partidas: (Partida & {piezas: number | null; reintegradas: number | null})[];
  cobro: Cobro | null; nuevo_metodo: string;
}

@Component({
  imports: [Aviso, Paginador, RouterLink, FormsModule, LucideAngularModule],
  templateUrl: './ventas.html',
})
export class Ventas {
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly admin = this.api.account()?.rol === 'Administrador';
  readonly rows = signal<Fila[]>([]);
  readonly products = signal<Producto[]>([]);
  readonly showPos = signal(false);
  readonly order = signal<Pedido | null>(null);
  readonly historialCorrecciones = signal<Correccion[]>([]);
  readonly datosCorreccion = signal<DatosCorreccion | null>(null);
  readonly correccion = signal<EdicionCorreccion | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly actionLabel: Record<string,string> = {Confirmado:'Confirmar', Listo:'Marcar listo', Entregado:'Confirmar entrega'};
  readonly nextState: Record<string,string> = {Solicitado:'Confirmado', 'Pendiente de producción':'Confirmado', Confirmado:'Listo', Listo:'Entregado'};
  readonly metodos = ['Efectivo', 'Transferencia', 'Tarjeta', 'Simulado'];
  metodoMostrador = 'Efectivo';
  formatoMoneda = formatoMoneda;
  pieces: Record<number, number> = {};
  filter = false;
  customerId: string | null = null;
  search = '';
  readonly fechaLocal = fechaLocal;
  incidencia: {row: Fila; tipo: string; motivo: string; retiro: string; devuelto: boolean; referencia: string} | null = null;
  private reference = '';

  constructor() {
    this.route.queryParamMap.pipe(takeUntilDestroyed(inject(DestroyRef))).subscribe(params => {
      this.customerId = params.get('cliente');
      this.order.set(null);
      this.correccion.set(null);
      this.filter = params.get('filtro') === 'pendientes';
      void this.load();
    });
  }
  pickup(row: Fila) { return fechaLocal(row['retiro'], true); }
  pasoLaCita(row: Fila) {
    const retiro = row['retiro'];
    return typeof retiro === 'string' && retiro < relojLeon.format(new Date()).replace(' ', 'T');
  }
  history(detail: Pedido) { return detail.historial.map(event => event['estado']).join(' → '); }
  next(row: Fila) {
    if (this.requiereAnticipo(row)) return undefined;
    if (row['estado'] === 'Confirmado' && row['retiro']) {
      const hoy = relojLeon.format(new Date()).slice(0, 10);
      if (String(row['retiro']).slice(0,10) > hoy) return undefined;
    }
    if (row['estado'] === 'Listo' && !row['metodo_pago']) return undefined;
    return this.nextState[String(row['estado'])];
  }
  saldo(row: Fila) { return Number(row['total']) - Number(row['anticipo'] ?? 0); }
  requiereAnticipo(row: Fila) {
    return ['Solicitado', 'Pendiente de producción'].includes(String(row['estado'])) && !row['anticipo'] && !row['metodo_pago'];
  }
  async registrarAnticipo(row: Fila, metodo: string) {
    await this.mutate(async () => {
      await this.api.post('pedidos/' + row['id'] + '/anticipo', {metodo});
      if (this.order()?.folio === row['folio']) await this.detail(row);
      this.notice.set('Anticipo del 50 % registrado.');
    });
  }
  async cobrar(row: Fila, metodo: string) {
    await this.mutate(async () => {
      await this.api.post('pedidos/' + row['id'] + '/pago', {metodo});
      if (this.order()?.folio === row['folio']) await this.detail(row);
      this.notice.set('Pago registrado. Ya puedes confirmar la entrega.');
    });
  }
  total() { return this.products().reduce((sum,item) => sum + Number(item.precio) * (this.pieces[item.id] || 0),0); }
  async load() {
    const query = new URLSearchParams();
    if (this.customerId) query.set('cliente', this.customerId);
    if (this.filter) query.set('filtro', 'pendientes');
    if (this.search.trim()) query.set('buscar', this.search.trim());
    try { this.rows.set(await this.api.list('pedidos?' + query)); }
    catch (error) { this.error.set(mensajeError(error)); }
  }
  async openPos() {
    this.error.set('');
    this.notice.set('');
    try {
      this.products.set(await this.api.list<Producto>('productos/publico'));
      this.pieces = {};
      this.reference = crypto.randomUUID();
      this.showPos.set(true);
    } catch (error) { this.error.set(mensajeError(error)); }
  }
  async sell() {
    await this.mutate(async () => {
      const partidas = Object.entries(this.pieces).filter(([,count]) => count > 0)
        .map(([id, piezas]) => ({producto_id:Number(id), piezas}));
      const result = await this.api.post<Comprobante>('pedidos/mostrador',{partidas, referencia: this.reference, metodo: this.metodoMostrador});
      this.notice.set('Venta ' + result.folio + ' registrada por ' + formatoMoneda(result.total) + '.');
      this.showPos.set(false);
    });
  }
  async detail(row: Fila) {
    this.correccion.set(null);
    this.datosCorreccion.set(null);
    this.historialCorrecciones.set([]);
    try {
      const id = Number(row['id']);
      const [detalle, cambios] = await Promise.all([
        this.api.get<Pedido>('pedidos/' + id),
        this.api.get<DatosCorreccion>('pedidos/' + id + '/correcciones'),
      ]);
      this.order.set(detalle);
      this.datosCorreccion.set(cambios);
      this.historialCorrecciones.set(cambios.historial);
    } catch (error) { this.error.set(mensajeError(error)); }
  }

  abrirCorreccion(id: number, tipo: EdicionCorreccion['tipo']) {
    const datos = this.datosCorreccion();
    if (!datos) return;
    this.incidencia = null;
    this.correccion.set({
      id, referencia: crypto.randomUUID(), tipo, motivo:'', cobro:null, nuevo_metodo:'',
      partidas: datos.partidas.filter(p => p.disponibles > 0).map(p => ({
        ...p, piezas:tipo === 'Anulación' ? p.disponibles : null, reintegradas:0,
      })),
    });
  }

  totalDevolucion(form: EdicionCorreccion) {
    return form.partidas.reduce((total, pieza) => total + (pieza.piezas ?? 0) * Number(pieza.precio), 0);
  }

  metodosCorregibles() {
    return (this.datosCorreccion()?.cobros ?? []).filter(c => c.metodo !== 'Tarjeta simulada' && c.metodo !== 'Simulado');
  }

  async guardarCorreccion() {
    const form = this.correccion();
    if (!form) return;
    const {id, tipo, motivo, referencia, cobro, nuevo_metodo} = form;
    const partidas = form.partidas.filter(p => p.piezas).map(p => ({
      producto_id:p.producto_id, piezas:p.piezas, reintegradas:p.reintegradas ?? 0,
    }));
    const datos = tipo === 'Método de pago' ? {concepto:cobro?.concepto, metodo:cobro?.metodo,importe:cobro?.importe,nuevo_metodo} : {partidas};
    await this.mutate(async () => {
      await this.api.post('pedidos/' + id + '/correcciones', {tipo,motivo,referencia,...datos});
      await this.detail({id});
      this.notice.set('Corrección registrada en ventas y caja.');
    });
  }

  abrirIncidencia(row: Fila, tipo: string) {
    this.error.set('');
    this.correccion.set(null);
    this.incidencia = {row, tipo, motivo:'', retiro:'', devuelto:false, referencia:''};
    requestAnimationFrame(() => document.getElementById('formulario-recoleccion')?.focus());
  }

  async guardarIncidencia() {
    const actual = this.incidencia;
    if (!actual || this.fechaSinCambio(actual)) return;
    const {row, ...datos} = actual;
    await this.mutate(async () => {
      const resultado = await this.api.post<{estado: string; retiro: string | null}>(
        'pedidos/' + row['id'] + '/incidencias', datos,
      );
      this.incidencia = null;
      if (this.order()?.folio === row['folio']) await this.detail(row);
      this.notice.set(datos.tipo === 'Reprogramación' && resultado.retiro
        ? `Nueva recolección guardada para el ${fechaLocal(resultado.retiro, true)} (hora de León).`
        : 'Incidencia registrada.');
    });
  }

  fechaSinCambio(actual: NonNullable<Ventas['incidencia']>) {
    return actual.tipo === 'Reprogramación' && actual.retiro === String(actual.row['retiro']).slice(0, 16);
  }

  cobrado(row: Fila) { return Boolean(row['metodo_pago'] || row['anticipo']); }

  async update(row: Fila, status: string) {
    await this.mutate(async () => {
      await this.api.post('pedidos/'+row['id']+'/estado',{estado:status});
      if (this.order()?.folio === row['folio']) await this.detail(row);
      this.notice.set('Pedido ' + status.toLowerCase() + '.');
    });
  }
  private async mutate(action: () => Promise<unknown>) {
    if (this.busy()) return;
    this.notice.set('');
    this.error.set('');
    this.busy.set(true);
    try { await action(); await this.load(); }
    catch (error) { this.error.set(mensajeError(error)); } finally { this.busy.set(false); }
  }
}
