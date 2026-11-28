import { Aviso } from '../../core/aviso';
import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { Api, ResumenPanel, mensajeError, formatoMoneda } from '../../core/api';

@Component({
  imports: [Aviso, RouterLink, LucideAngularModule],
  templateUrl: './panel.html',
})
export class VistaPanel {
  private api = inject(Api);
  data = signal<ResumenPanel | null>(null);
  error = signal('');
  formatoMoneda = formatoMoneda;
  quantity = Number;
  readonly primary = [
    { key: 'ingresos', title: 'Ventas cobradas hoy', note: 'Cobros de hoy menos devoluciones', icon: 'wallet', path: 'pedidos', filter: '' },
    { key: 'ganancia', title: 'Ganancia bruta estimada del día', note: 'Pedidos entregados y pagados con costo calculado', icon: 'calculator', path: 'costos', filter: '' },
    { key: 'pedidos', title: 'Pedidos abiertos', note: 'Solicitudes y recolecciones', icon: 'shopping-bag', path: 'pedidos', filter: 'pendientes' },
    { key: 'tandas', title: 'Tandas pendientes', note: 'Programadas o en proceso', icon: 'flame', path: 'produccion', filter: 'pendientes' },
    { key: 'insumos', title: 'Ingredientes bajos', note: 'Por debajo del mínimo', icon: 'boxes', path: 'ingredientes', filter: 'bajo' },
  ];
  readonly areas = [
    { key: 'compras', note: 'por recibir', title: 'Compras y abastecimiento', path: 'compras', icon: 'truck', filter: 'pendientes' },
    { key: 'vitrina', note: 'con disponibilidad', title: 'Productos', path: 'productos', icon: 'croissant', filter: '' },
    { key: 'recetas', note: 'recetas vigentes', singular: 'receta vigente', title: 'Recetas y simulador', path: 'recetas', icon: 'book-open', filter: '' },
    { key: 'recetas', note: 'costos calculados', singular: 'costo calculado', title: 'Análisis de costos', path: 'costos', icon: 'calculator', filter: '' },
    { key: 'proveedores', note: 'registrados', singular: 'registrado', title: 'Proveedores', path: 'proveedores', icon: 'package', filter: '' },
    { key: 'clientes', note: 'registrados', singular: 'registrado', title: 'Clientes', path: 'clientes', icon: 'users', filter: '' },
    { key: 'usuarios', note: 'cuentas activas', singular: 'cuenta activa', title: 'Usuarios y permisos', path: 'usuarios', icon: 'shield-check', filter: '' },
  ];
  constructor() {
    this.api.get<ResumenPanel>('panel').then(data => this.data.set(data)).catch(error => this.error.set(mensajeError(error)));
  }
}
