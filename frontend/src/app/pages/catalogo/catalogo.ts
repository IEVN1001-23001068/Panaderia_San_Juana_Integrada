import { Aviso } from '../../core/aviso';
import { Paginador } from '../../core/paginador';
import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { LucideAngularModule } from 'lucide-angular';
import { Api, mensajeError, Fila, formatoMoneda } from '../../core/api';
import { fotoProducto } from '../../core/foto-producto';
import { fechaLocal } from '../../core/fechas';

type Field = { key: string; label: string; type?: 'formatoMoneda' | 'number' | 'boolean' | 'password'; choices?: string[] };
type CatalogConfig = { fields: Field[]; columns: Field[]; note: string; create?: string };
const name: Field = {key:'nombre', label:'Nombre'};
const contact: Field = {key:'contacto', label:'Contacto'};
const active: Field = {key:'activo', label:'Activo', type:'boolean'};
const unit: Field = {key:'unidad', label:'Unidad', choices:['kg','L','pza']};
const cost: Field = {key:'costo', label:'Costo unitario', type:'formatoMoneda'};
const min: Field = {key:'minimo', label:'Existencias mínimas', type:'number'};
const desc: Field = {key:'descripcion', label:'Descripción'};
const price: Field = {key:'precio', label:'Precio', type:'formatoMoneda'};
const mail: Field = {key:'correo', label:'Correo'};
const role: Field = {key:'rol', label:'Rol', choices:['Administrador','Panadero','Vendedor']};
const cfg: Record<string,CatalogConfig> = {
  ingredientes: {fields:[name,unit,min,cost], columns:[name,unit,{key:'disponible',label:'Existencia',type:'number'},min,cost,{key:'caducidad',label:'Próxima caducidad'}], note:'Existencias disponibles, mínimos y caducidad de materias primas.', create:'Nuevo ingrediente'},
  productos: {fields:[name,desc,price,active], columns:[name,price,{key:'existencias',label:'Existencias',type:'number'},{key:'disponible',label:'Disponibles',type:'number'},active], note:'Precios públicos y existencias disponibles después de reservas.', create:'Nuevo producto'},
  proveedores: {fields:[name,contact,{key:'telefono',label:'Teléfono'},{key:'insumos',label:'Suministros'}], columns:[], note:'Directorio y materias primas que suministra cada proveedor.', create:'Nuevo proveedor'},
  clientes: {fields:[name,contact,{key:'tipo',label:'Tipo',choices:['Particular','Empresa']}], columns:[name,contact,{key:'tipo',label:'Tipo'},{key:'pedidos',label:'Pedidos',type:'number'}], note:'Contactos comerciales de particulares y empresas.', create:'Nuevo cliente'},
  usuarios: {fields:[name,mail,role,{key:'clave',label:'Contraseña (12 caracteres o más)',type:'password'}], columns:[name,mail,role,active], note:'Cuentas de acceso para administración, producción y ventas.', create:'Nueva cuenta'},
  costos: {fields:[], columns:[name,{key:'insumos',label:'Insumos',type:'formatoMoneda'},{key:'indirectos',label:'Indirectos',type:'formatoMoneda'},{key:'tanda',label:'Por tanda',type:'formatoMoneda'},{key:'unidad',label:'Por pieza',type:'formatoMoneda'},price,{key:'margen',label:'Margen estimado'}], note:'Costo de recetas vigentes y margen bruto estimado por producto.'},
};

@Component({
  imports: [Aviso, Paginador, FormsModule, RouterLink, LucideAngularModule],
  templateUrl: './catalogo.html',
})
export class Catalogo {
  readonly fechaLocal = fechaLocal;
  readonly api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly module: string = this.route.snapshot.data['module'];
  readonly title = this.route.snapshot.data['title'];
  readonly config = cfg[this.module];
  readonly canEdit = this.config.fields.length > 0 && (this.api.account()?.rol === 'Administrador' || this.module === 'clientes');
  readonly actions = this.canEdit || this.module === 'ingredientes' || this.module === 'costos';
  readonly columns = (this.config.columns.length ? this.config.columns : this.config.fields)
    .filter(field => field.key !== 'costo' || this.api.account()?.rol !== 'Panadero');
  readonly data = signal<Fila[]>([]);
  readonly history = signal<Fila[] | null>(null);
  readonly error = signal('');
  readonly loading = signal(true);
  readonly busy = signal(false);
  editing: Fila | null = null;
  private imageFile: File | null = null;
  private imagePreview = '';
  imageError = '';
  currentPhoto = '';
  entrada: {ingrediente: Fila; existencia: number | null; anterior: number; caducidad: string; referencia: string} | null = null;
  historyName = '';
  search = '';
  filter = '';

  constructor() {
    const destroy = inject(DestroyRef);
    destroy.onDestroy(() => this.closeEditor());
    this.route.queryParamMap.pipe(takeUntilDestroyed(destroy)).subscribe(params => {
      if (this.module === 'productos') this.search = params.get('buscar') ?? '';
      this.filter = params.get('filtro') === 'bajo' ? 'bajo' : '';
      void this.load();
    });
  }

  async load() {
    this.loading.set(true);
    try { this.data.set(await this.api.list(this.module + (this.filter ? '?filtro=' + this.filter : ''))); }
    catch (error) { this.error.set(mensajeError(error)); } finally { this.loading.set(false); }
  }

  filtered() {
    const query = this.search.trim().toLocaleLowerCase('es-MX');
    return this.data().filter(row => String(row['nombre']).toLocaleLowerCase('es-MX').includes(query));
  }
  numero(field: Field) {
    return field.type === 'number' || field.type === 'formatoMoneda' || field.key === 'margen';
  }

  display(row: Fila, field: Field) {
    const value = row[field.key];
    if (field.key === 'caducidad') return fechaLocal(value);
    if (value === null || value === undefined) return '—';
    if (field.type === 'formatoMoneda') return formatoMoneda(value);
    if (field.type === 'number') return Number(value);
    if (field.type === 'boolean') return value ? 'Sí' : 'No';
    if (field.key === 'margen') return value + ' %';
    return value;
  }
  open(row?: Fila) {
    this.closeEditor();
    if (row && this.module === 'productos') {
      this.currentPhoto = fotoProducto(Number(row['id']), String(row['nombre']), Boolean(row['tiene_imagen']));
    }
    this.error.set('');
    this.entrada = null;
    this.editing = Object.fromEntries(this.config.fields.map(field => [field.key,
      row?.[field.key] ?? (field.type === 'boolean' ? true : field.choices?.[0] ?? '')]));
    if (row) {
      this.editing['id'] = row['id'];
      if (this.module === 'ingredientes') this.editing['disponible'] = row['disponible'];
    }
  }

  get previewUrl() {
    return this.imagePreview || this.currentPhoto;
  }

  selectImage(input: HTMLInputElement) {
    if (this.imagePreview) URL.revokeObjectURL(this.imagePreview);
    this.imagePreview = '';
    this.imageFile = null;
    this.imageError = '';
    const file = input.files?.[0];
    if (!file) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024) {
      this.imageError = 'Selecciona una imagen JPG, PNG o WebP de hasta 5 MB.';
      input.value = '';
      return;
    }
    this.imageFile = file;
    this.imagePreview = URL.createObjectURL(file);
  }

  closeEditor() {
    if (this.imagePreview) URL.revokeObjectURL(this.imagePreview);
    this.imagePreview = '';
    this.imageFile = null;
    this.imageError = '';
    this.currentPhoto = '';
    this.editing = null;
  }

  async save() {
    if (!this.editing || this.busy() || this.imageError) return;
    const {id, disponible: _disponible, ...data} = this.editing;
    let payload: object = data;
    if (this.imageFile) {
      const form = new FormData();
      for (const [key, value] of Object.entries(data)) form.set(key, String(value));
      form.set('imagen', this.imageFile);
      payload = form;
    }
    await this.mutate(async () => {
      if (id) await this.api.put(this.module + '/' + id, payload);
      else await this.api.post(this.module, payload);
      this.closeEditor();
    });
  }
  abrirEntrada(ingrediente: Fila) {
    this.error.set('');
    this.editing = null;
    const anterior = Number(ingrediente['disponible']);
    this.entrada = {ingrediente, existencia:anterior, anterior, caducidad:'', referencia:crypto.randomUUID()};
  }

  async guardarEntrada() {
    const entrada = this.entrada;
    if (!entrada || this.busy() || entrada.existencia === null || entrada.existencia < 0 ||
        (entrada.existencia > entrada.anterior && !entrada.caducidad)) return;
    const {ingrediente, anterior, ...datos} = entrada;
    await this.mutate(async () => {
      await this.api.post('ingredientes/' + ingrediente['id'] + '/ajuste', {...datos, existencia_anterior: anterior});
      this.entrada = null;
      await this.showHistory(ingrediente);
    });
  }

  async toggle(row: Fila) {
    await this.mutate(() => this.api.post('usuarios/' + row['id'] + '/estado', {activo: !row['activo']}));
  }
  origenMovimiento(evento: unknown) {
    const [origen, referencia] = String(evento ?? '').split(':');
    if (origen === 'ajuste') return 'Ajuste de existencia';
    if (origen === 'entrada') return 'Entrada manual';
    if (origen === 'compra') return 'Recepción de compra';
    if (origen === 'tanda') return 'Consumo de tanda #' + referencia;
    if (origen === 'demo') return 'Inventario de demostración';
    return 'Movimiento de inventario';
  }

  async showHistory(row: Fila) {
    this.error.set('');
    this.historyName = String(row['nombre']);
    try { this.history.set(await this.api.list('ingredientes/' + row['id'] + '/movimientos')); }
    catch (error) { this.error.set(mensajeError(error)); }
  }
  private async mutate(action: () => Promise<unknown>) {
    this.busy.set(true);
    this.error.set('');
    try { await action(); await this.load(); }
    catch (error) { this.error.set(mensajeError(error)); } finally { this.busy.set(false); }
  }
}
