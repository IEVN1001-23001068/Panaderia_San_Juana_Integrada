import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

export type Rol = 'Administrador' | 'Panadero' | 'Vendedor';
export type Fila = Record<string, string | number | boolean | null>;
export interface Cuenta { id: number; nombre: string; correo: string; rol: Rol; }
export interface Producto { id: number; nombre: string; descripcion: string; precio: string; disponible: number; rendimiento: number | null; tiene_imagen: boolean; }
export interface PartidaIngrediente { ingrediente_id: number; nombre: string; unidad: string; cantidad: string; }
export interface Receta { id: number; producto_id: number; nombre: string; rendimiento: number; version: number; indirectos?: string; ingredientes: PartidaIngrediente[]; }
export interface PartidaPedido { producto_id: number; nombre: string; piezas: number; precio: string; }
export interface Comprobante { folio: string; estado: string; total: string; anticipo_requerido?: string | number; pago_simulado?: {tarjeta: string; importe: string; saldo: string} | null; retiro?: string; partidas?: PartidaPedido[]; }
export interface PedidoCliente extends Comprobante {
  modalidad: string;
  avisos?: Fila[];
  incidencias?: Fila[];
  saldo: string;
  cobros?: {concepto: string; metodo: string; importe: string; creado: string}[];
}
export interface Pedido extends Comprobante {
  id: number;
  incidencias: Fila[];
  programacion: Fila[];
  devoluciones: Fila[];
  anticipo: {importe: string; metodo: string} | null;
  pago: {metodo: string; importe: string; creado: string} | null;
  faltantes: {producto: string; piezas: number}[]; nombre: string | null; contacto: string | null; historial: Fila[]; }
export interface ResumenPanel { metricas: Record<string, string | number>; pedidos: Fila[]; alertas: Fila[]; fecha: string; }
export interface Simulacion { tandas: number; sobrantes: number; ingredientes: PartidaIngrediente[]; }

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  private token = sessionStorage.getItem('sj-session');
  readonly account = signal<Cuenta | null>(null);
  readonly servidorDisponible = signal(true);
  readonly restoring = signal(Boolean(this.token));

  constructor() {
    if (this.token) void this.restore();
  }

  async restore() {
    try {
      this.account.set(await this.get<Cuenta>('sesion'));
    } catch {
      this.account.set(null);
    } finally {
      this.restoring.set(false);
    }
  }

  async login(correo: string, clave: string) {
    const reply = await this.post<{ token: string; usuario: Cuenta }>('sesion', { correo, clave });
    this.token = reply.token;
    sessionStorage.setItem('sj-session', reply.token);
    this.account.set(reply.usuario);
    return reply.usuario;
  }

  async logout() {
    try {
      await this.post('sesion/cerrar', {});
    } finally {
      this.forget();
    }
  }

  private forget() {
    this.token = null;
    sessionStorage.removeItem('sj-session');
    this.account.set(null);
  }

  private async request<T>(method: string, path: string, body?: object): Promise<T> {
    if (!navigator.onLine) {
      throw new Error('Sin conexión. Conéctate al servidor y vuelve a intentar.');
    }
    const headers = this.token ? { Authorization: 'Bearer ' + this.token } : undefined;
    try {
      const response = await firstValueFrom(this.http.request<T>(method, '/api/' + path, { body, headers }));
      this.servidorDisponible.set(true);
      return response;
    } catch (error) {
      if (error instanceof HttpErrorResponse) {
        if ([0, 502, 503, 504].includes(error.status)) this.servidorDisponible.set(false);
        if (error.status === 401 && !(method === 'POST' && path === 'sesion') && !path.startsWith('pedidos/cuenta/')) this.forget();
        throw new Error(error.error?.error ?? 'La conexión no está disponible. Intenta de nuevo.');
      }
      throw error;
    }
  }

  get<T>(path: string) { return this.request<T>('GET', path); }
  post<T>(path: string, body: object) { return this.request<T>('POST', path, body); }
  put<T>(path: string, body: object) { return this.request<T>('PUT', path, body); }
  async list<T = Fila>(path: string) { return (await this.get<{ datos: T[] }>(path)).datos; }
}

export const formatoMoneda = (value: unknown) => new Intl.NumberFormat('es-MX', {
  style: 'currency', currency: 'MXN',
}).format(Number(value ?? 0));

export const mensajeError = (error: unknown) => error instanceof Error ? error.message : 'Ocurrió un error.';
