import { Aviso } from '../../core/aviso';
import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, DestroyRef, ElementRef, inject, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { fotoProducto } from '../../core/foto-producto';
import { Api, PedidoCliente, Producto, Comprobante, mensajeError, formatoMoneda } from '../../core/api';
import { fechaLocal } from '../../core/fechas';

@Component({
  imports: [Aviso, FormsModule, RouterLink, LucideAngularModule, NgTemplateOutlet],
  templateUrl: './tienda.html',
  styleUrl: './tienda.css',
})
export class Tienda {
  readonly fechaLocal = fechaLocal;
  readonly minimums = signal<Record<string, number> | null>(null);
  readonly profile = signal<{nombre: string; correo: string} | null>(null);
  readonly history = signal<PedidoCliente[]>([]);
  readonly order = signal<PedidoCliente | null>(null);
  readonly orderError = signal('');
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  readonly accountPage = Boolean(this.route.snapshot.data['account']);
  get folio() { return this.route.snapshot.paramMap.get('folio'); }
  readonly tarjeta = {titular:'', numero:'', vencimiento:'', cvv:''};
  readonly accountError = signal('');
  readonly accountBusy = signal(false);
  readonly registering = signal(false);
  private customerToken = sessionStorage.getItem('sj-customer') ?? '';
  private api = inject(Api);
  readonly checkout = Boolean(inject(ActivatedRoute).snapshot.data['checkout']);
  readonly policy = signal<{hoy:string; ahora:string; manana_desde:string; tarde_desde:string; primera_tanda_hasta:string; apertura:string; cierre:string; dias_primera_tanda:number; cerrados:string[]} | null>(null);
  readonly products = signal<Producto[]>([]);
  readonly cart = signal<Record<number, number>>(JSON.parse(sessionStorage.getItem('sj-cart') ?? '{}'));
  private readonly cartDialog = viewChild<ElementRef<HTMLDialogElement>>('localCart');
  openCart() { this.cartDialog()?.nativeElement.showModal(); }
  readonly loadError = signal('');
  readonly error = signal('');
  readonly busy = signal(false);
  readonly receipt = signal<Comprobante | null>(null);
  readonly selected = computed(() => this.products().filter(product => this.cart()[product.id] > 0));
  readonly numberOfPieces = computed(() => Object.values(this.cart()).reduce((sum, count) => sum + count, 0));
  readonly total = computed(() => this.selected().reduce((sum, item) => sum + Number(item.precio) * this.cart()[item.id], 0));
  formatoMoneda = formatoMoneda;
  readonly mode = computed(() => {
    const umbrales = this.minimums();
    if (!umbrales) return '';
    const total = Math.round(this.total() * 100);
    if (total >= umbrales['Mayoreo'] * 100) return 'Mayoreo';
    return total >= umbrales['Menudeo'] * 100 ? 'Menudeo' : 'Venta libre';
  });
  readonly faltanPiezas = computed(() =>
    this.selected().some(item => this.cart()[item.id] > Number(item.disponible))
  );
  pickup = '';

  constructor() {
    this.registering.set(this.route.snapshot.queryParamMap.get('registro') === '1');
    this.route.paramMap.pipe(takeUntilDestroyed(inject(DestroyRef))).subscribe(() => {
      this.order.set(null);
      this.orderError.set('');
      this.clearCard();
      void this.refreshAccount();
    });
    if (this.checkout) {
      this.api.get<NonNullable<ReturnType<typeof this.policy>>>('pedidos/recoleccion')
        .then(data => this.policy.set(data)).catch(error => this.loadError.set(mensajeError(error)));
    }
    this.api.get<Record<string, number>>('pedidos/minimos').then(data => this.minimums.set(data))
      .catch(error => this.loadError.set(mensajeError(error)));
    this.api.list<Producto>('productos/publico').then(data => this.products.set(data))
      .catch(error => this.loadError.set(mensajeError(error)));
  }

  add(id: number, change: number) {
    if (this.busy()) return;
    this.receipt.set(null);
    this.storeCart({ ...this.cart(), [id]: Math.max(0, Math.min(5000, (this.cart()[id] ?? 0) + change)) });
  }

  setQuantity(id: number, quantity: number | null) {
    if (this.busy() || quantity === null) return;
    this.storeCart({ ...this.cart(), [id]: Math.min(5000, Math.max(1, Math.floor(quantity))) });
  }

  async refreshAccount() {
    const token = this.customerToken;
    const folio = this.folio;
    if (!token) return;
    try {
      const data = await this.api.post<{perfil: {nombre: string; correo: string}; pedidos: PedidoCliente[]}>(
        'pedidos/cuenta/historial', {sesion_cliente: token});
      if (token !== this.customerToken) return;
      this.profile.set(data.perfil);
      this.history.set(data.pedidos);
      if (folio) {
        try {
          const order = await this.api.post<PedidoCliente>(
            'pedidos/cuenta/pedidos/' + encodeURIComponent(folio), {sesion_cliente: token});
          if (token === this.customerToken && folio === this.folio) this.order.set(order);
        } catch (error) {
          if (token === this.customerToken && folio === this.folio) this.orderError.set(mensajeError(error));
        }
      }
    } catch (error) {
      if (token !== this.customerToken) return;
      this.profile.set(null);
      this.history.set([]);
      this.accountError.set(mensajeError(error));
    }
  }

  async access(event: Event) {
    event.preventDefault();
    if (this.accountBusy()) return;
    const form = new FormData(event.currentTarget as HTMLFormElement);
    this.accountError.set('');
    this.accountBusy.set(true);
    try {
      const path = this.registering() ? 'registrar' : 'entrar';
      const data = await this.api.post<{token: string}>('pedidos/cuenta/' + path, Object.fromEntries(form));
      this.customerToken = data.token;
      sessionStorage.setItem('sj-customer', data.token);
      await this.refreshAccount();
      if (this.route.snapshot.queryParamMap.get('volver') === 'pedido' && this.profile()) await this.router.navigate(['/pedido']);
    } catch (error) { this.accountError.set(mensajeError(error)); }
    finally { this.accountBusy.set(false); }
  }

  async signOut() {
    try { await this.api.post('pedidos/cuenta/salir', {sesion_cliente: this.customerToken}); }
    catch (error) { this.accountError.set(mensajeError(error)); }
    finally {
      this.customerToken = '';
      sessionStorage.removeItem('sj-customer');
      this.profile.set(null);
      this.history.set([]);
      this.order.set(null);
      this.clearCard();
    }
  }

  private storeCart(items: Record<number, number>) {
    this.cart.set(items);
    sessionStorage.setItem('sj-cart', JSON.stringify(items));
  }

  readonly fotoProducto = fotoProducto;

  pickupError() {
    const policy = this.policy();
    if (!this.pickup || !policy) return '';
    const [date, time] = this.pickup.split('T');
    if (time < policy.apertura || time >= policy.cierre) {
      return 'Elige una hora desde las ' + policy.apertura + ' y antes de las ' + policy.cierre + '.';
    }
    if (this.pickup <= policy.ahora) return 'Elige una fecha y hora de recolección futuras.';
    if (policy.cerrados.includes(date)) return 'La panadería está cerrada ese día.';
    if (time < policy.primera_tanda_hasta && date < policy.manana_desde) {
      return 'Para las primeras tandas, elige desde ' + fechaLocal(policy.manana_desde) + '.';
    }
    if (this.mode() === 'Mayoreo' && date < policy.tarde_desde) {
      return 'El mayoreo se recoge a partir de ' + fechaLocal(policy.tarde_desde) + '.';
    }
    if (this.faltanPiezas() && (date === policy.hoy)) {
      return 'No hay suficientes piezas para hoy. Ajusta las cantidades o elige otra fecha para producción.';
    }
    return '';
  }

  private clearCard() {
    Object.assign(this.tarjeta, {titular:'', numero:'', vencimiento:'', cvv:''});
  }

  cardComplete() {
    return !!this.tarjeta.titular.trim() && /^[0-9 -]{16,23}$/.test(this.tarjeta.numero) &&
      /^\d{2}\/\d{2}$/.test(this.tarjeta.vencimiento) && /^\d{3}$/.test(this.tarjeta.cvv);
  }

  canPay(order: PedidoCliente) {
    return Number(order.saldo) > 0 && ['Confirmado', 'Listo'].includes(order.estado) &&
      ['Menudeo', 'Mayoreo'].includes(order.modalidad);
  }

  async payBalance() {
    const order = this.order();
    if (!order || !this.canPay(order) || !this.cardComplete() || this.busy()) return;
    const token = this.customerToken;
    this.busy.set(true);
    this.orderError.set('');
    try {
      const detail = await this.api.post<PedidoCliente>(
        'pedidos/cuenta/pedidos/' + encodeURIComponent(order.folio) + '/pago',
        {sesion_cliente: token, tarjeta: this.tarjeta});
      if (this.customerToken === token) this.order.set(detail);
      this.clearCard();
    } catch (error) {
      if (this.customerToken === token) this.orderError.set(mensajeError(error));
    } finally { this.busy.set(false); }
  }

  get importeSimulado() {
    const centavos = Math.round(this.total() * 100);
    return (this.mode() === 'Venta libre' ? centavos : Math.ceil(centavos / 2)) / 100;
  }

  private intento?: {datos: string; referencia: string};

  async submit() {
    if (!this.profile() || !this.customerToken || !this.cardComplete() || !this.mode() || this.busy() || !this.pickup || !this.policy() || this.pickupError()) return;
    this.busy.set(true);
    this.error.set('');
    try {
      const partidas = this.selected().map(product => ({ producto_id: product.id, piezas: this.cart()[product.id] }));
      const solicitud = {partidas, retiro:this.pickup, total_esperado:this.total().toFixed(2),
        sesion_cliente:this.customerToken};
      const datos = JSON.stringify(solicitud);
      if (this.intento?.datos !== datos) {
        this.intento = {datos, referencia:crypto.randomUUID()};
      }
      const receipt = await this.api.post<Comprobante>('pedidos/solicitar',
        {...solicitud, tarjeta:this.tarjeta, referencia:this.intento.referencia});
      this.intento = undefined;
      this.receipt.set(receipt);
      this.storeCart({});
      this.clearCard();
      await this.router.navigate(['/mi-cuenta/pedidos', receipt.folio]);
    } catch (error) { this.error.set(mensajeError(error)); } finally { this.busy.set(false); }
  }

}
