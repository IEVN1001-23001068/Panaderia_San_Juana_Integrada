import { Aviso } from '../../core/aviso';
import { Paginador } from '../../core/paginador';
import { DecimalPipe } from '@angular/common';
import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { LucideAngularModule } from 'lucide-angular';
import { Api, Fila, Receta, formatoMoneda, mensajeError } from '../../core/api';
import { fechaLocal } from '../../core/fechas';

const boxSizes = {
  pza: [6, 12, 18, 24, 30, 60, 90, 180, 360],
  kg: [0.5, 1, 2, 5, 10, 12, 20, 25],
  L: [0.5, 1, 2, 5, 6, 10, 12, 20],
};

type InsumoTanda = {ingrediente_id: number; nombre: string; unidad: string; previsto: string};
type DatosInsumos = {
  estado: string; insumos: InsumoTanda[]; interrupcion: {motivo: string; usuario: string; creado: string} | null;
  consumos: {ingrediente_id: number; cantidad: string}[];
};
type DetalleCompra = {id: number; partidas: Fila[]; historial: Fila[]; entregas: Fila[]};
type Recepcion = {detalle: Fila; cantidad: number | null; maxima: number; caducidad: string};
type PurchaseLine = {
  presentacion: 'Unidad' | 'Caja';
  contenido: number | 'otro' | null;
  unidades_por_caja: number | null;
  ingrediente_id: number | null;
  cantidad: number | null;
  caducidad: string;
  costo: number | null;
};
const blankLine = (): PurchaseLine => ({
  presentacion: 'Unidad', contenido: null, unidades_por_caja: null,
  ingrediente_id: null, cantidad: null, caducidad: '', costo: null,
});

@Component({
  imports: [Aviso, Paginador, RouterLink, FormsModule, LucideAngularModule, DecimalPipe],
  templateUrl: './operaciones.html',
})
export class Operaciones {
  readonly fechaLocal = fechaLocal;
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly module: string = this.route.snapshot.data['module'];
  readonly title = this.route.snapshot.data['title'];
  readonly purchase = this.module === 'compras';
  readonly canEdit = this.api.account()?.rol !== 'Vendedor';
  readonly columnasNumericas = new Set(['partidas', 'importe', 'cantidad', 'esperadas', 'aceptadas', 'merma', 'extras']);
  readonly columns = this.purchase ?
    [['id','Orden'],['proveedor','Proveedor'],['partidas','Partidas'],['importe','Importe'],['estado','Estado']] :
    [['id','Tanda'],['producto','Producto'],['programada','Fecha'],['cantidad','Tandas'],['esperadas','Esperadas'],['aceptadas','Aceptadas'],['merma','Merma'],['extras','Extras'],['estado','Estado']];
  readonly rows = signal<Fila[]>([]);
  readonly options = signal<Fila[]>([]);
  readonly ingredients = signal<Fila[]>([]);
  readonly recipes = signal<Receta[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  formatoMoneda = formatoMoneda;
  number = Number;
  readonly editing = signal(false);
  selected: number | null = null;
  count = 1;
  date = '';
  items = [blankLine()];
  completing: Fila | null = null;
  waste = 0;
  extra = 0;
  readonly purchaseDetail = signal<DetalleCompra | null>(null);
  readonly interrupcion = signal<{id: number; motivo: string; iniciada: boolean;
    insumos: (InsumoTanda & {usado: number | null})[]} | null>(null);
  readonly consumoGuardado = signal<DatosInsumos | null>(null);
  readonly cola = signal<Fila[]>([]);
  readonly recepcion = signal<{id: number; partidas: Recepcion[]; referencia: string} | null>(null);
  costEdit: {partida: Fila; costo: number | null; motivo: string} | null = null;
  filter = false;

  constructor() {
    this.route.queryParamMap.pipe(takeUntilDestroyed(inject(DestroyRef))).subscribe(params => {
      this.filter = params.get('filtro') === 'pendientes';
      void this.load();
    });
  }
  async load() {
    try {
      this.rows.set(await this.api.list(this.module + (this.filter ? '?filtro=pendientes' : '')));
      if (!this.purchase && this.canEdit) this.cola.set(await this.api.list('produccion/cola'));
    }
    catch (error) { this.error.set(mensajeError(error)); }
  }
  async open() {
    this.error.set('');
    try {
      if (this.purchase) {
        const [suppliers, ingredients] = await Promise.all([this.api.list('proveedores'), this.api.list('ingredientes')]);
        this.options.set(suppliers);
        this.ingredients.set(ingredients);
      } else this.recipes.set(await this.api.list<Receta>('recetas'));
      this.selected = null;
      this.date = '';
      this.count = 1;
      this.items = [blankLine()];
      this.editing.set(true);
    } catch (error) { this.error.set(mensajeError(error)); }
  }
  addLine() { this.items.push(blankLine()); }
  unidadIngrediente(item: PurchaseLine) {
    const unit = this.ingredients().find(ingredient => ingredient['id'] === item.ingrediente_id)?.['unidad'];
    return unit === 'pza' || unit === 'kg' || unit === 'L' ? unit : null;
  }

  tamanosCaja(unit: keyof typeof boxSizes) {
    return boxSizes[unit];
  }

  cambiarPresentacion(item: PurchaseLine) {
    item.contenido = null;
    item.unidades_por_caja = null;
    item.cantidad = null;
    item.costo = null;
  }

  contenidoCaja(item: PurchaseLine) {
    return item.contenido === 'otro' ? item.unidades_por_caja : item.contenido;
  }

  async save() {
    const data = this.purchase ? {proveedor_id:this.selected, partidas:this.items.map(item => ({
      ingrediente_id: item.ingrediente_id, presentacion: item.presentacion,
      cantidad: item.cantidad, caducidad: item.caducidad, costo: item.costo,
      unidades_por_caja: item.presentacion === 'Caja' ? this.contenidoCaja(item) : null,
    }))} :
      {receta_id:this.selected, cantidad:this.count, programada:this.date};
    await this.mutate(async () => {
      await this.api.post(this.module,data);
      this.editing.set(false);
    }, this.purchase ? 'Orden registrada.' : 'Tanda programada.');
  }
  async openPurchase(id: number) {
    this.error.set('');
    this.costEdit = null;
    try {
      const detail = await this.api.get<Omit<DetalleCompra, 'id'>>('compras/' + id + '/partidas');
      this.purchaseDetail.set({id, ...detail});
    } catch (error) { this.error.set(mensajeError(error)); }
  }

  async abrirRecepcion(id: number) {
    this.error.set('');
    try {
      const {partidas} = await this.api.get<Omit<DetalleCompra, 'id'>>('compras/' + id + '/partidas');
      this.recepcion.set({
        id, referencia: crypto.randomUUID(), partidas: partidas.map(detalle => ({
          detalle, cantidad: null,
          maxima: Math.round((Number(detalle['cantidad']) - Number(detalle['recibida'])) /
            Number(detalle['unidades_por_caja'] ?? 1) * 1000) / 1000,
          caducidad: String(detalle['caducidad']),
        })).filter(item => item.maxima > 0),
      });
    } catch (error) { this.error.set(mensajeError(error)); }
  }

  async guardarRecepcion() {
    const recepcion = this.recepcion();
    if (!recepcion) return;
    const partidas = recepcion.partidas.filter(item => item.cantidad).map(item => ({
      detalle_id: item.detalle['id'], cantidad: item.cantidad, caducidad: item.caducidad,
    }));
    if (!partidas.length) return;
    await this.mutate(async () => {
      await this.api.post('compras/' + recepcion.id + '/recibir', {partidas, referencia: recepcion.referencia});
      this.recepcion.set(null);
      await this.openPurchase(recepcion.id);
    }, 'Recepción registrada. Las cantidades faltantes siguen pendientes.');
  }

  async saveCost() {
    const purchase = this.purchaseDetail();
    const edit = this.costEdit;
    if (!purchase || !edit || edit.costo === null) return;
    await this.mutate(async () => {
      await this.api.put('compras/' + purchase.id + '/partidas/' + edit.partida['id'] + '/costo',
        {costo: edit.costo, costo_anterior: edit.partida['costo'], motivo: edit.motivo});
      await this.openPurchase(purchase.id);
    }, 'Costo corregido.');
  }

  async action(row: Fila, route: string, feedback: string) {
    await this.mutate(() => this.api.post(this.module + '/' + row['id'] + '/' + route, {}), feedback);
  }
  async abrirInterrupcion(tanda: Fila) {
    this.completing = null;
    this.consumoGuardado.set(null);
    this.error.set('');
    const id = Number(tanda['id']);
    try {
      const datos = await this.api.get<DatosInsumos>('produccion/' + id + '/insumos');
      if (datos.interrupcion) this.consumoGuardado.set(datos);
      else this.interrupcion.set({
        id, motivo:'', iniciada: datos.estado === 'En proceso',
        insumos: datos.insumos.map(item => ({...item, usado:0})),
      });
    } catch (error) { this.error.set(mensajeError(error)); }
  }

  async guardarInterrupcion() {
    const form = this.interrupcion();
    if (!form) return;
    const insumos = form.insumos.map(item => ({ingrediente_id:item.ingrediente_id, cantidad:item.usado}));
    await this.mutate(async () => {
      await this.api.post('produccion/' + form.id + '/interrumpir', {motivo:form.motivo, insumos});
      this.interrupcion.set(null);
    }, 'Tanda interrumpida. Se registró el consumo declarado.');
  }

  async finish() {
    if (!this.completing) return;
    const id = this.completing['id'];
    await this.mutate(async () => {
      await this.api.post(this.module + '/' + id + '/completar', {merma:this.waste, extras:this.extra});
      this.completing = null;
    }, 'Producción completada.');
  }
  private async mutate(action: () => Promise<unknown>, feedback: string) {
    if (this.busy()) return;
    this.error.set('');
    this.notice.set('');
    this.busy.set(true);
    try { await action(); this.notice.set(feedback); await this.load(); }
    catch (error) { this.error.set(mensajeError(error)); } finally { this.busy.set(false); }
  }
}
