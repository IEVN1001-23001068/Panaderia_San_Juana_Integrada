import { Routes } from '@angular/router';
import { navegacion } from './core/navegacion';
import { MarcoOperativo } from './layout/marco-operativo/marco-operativo';
import { AccesoPersonal } from './pages/acceso/acceso';
import { VistaPanel } from './pages/panel/panel';
import { Tienda } from './pages/tienda/tienda';
import { Catalogo } from './pages/catalogo/catalogo';
import { VistaRecetas } from './pages/recetas/recetas';
import { Operaciones } from './pages/operaciones/operaciones';
import { Finanzas } from './pages/finanzas/finanzas';
import { InventarioPan } from './pages/inventario-pan/inventario-pan';
import { Agenda } from './pages/agenda/agenda';
import { Ventas } from './pages/ventas/ventas';

const views = {
  agenda: Agenda, finanzas: Finanzas, 'inventario-pan': InventarioPan,
  panel: VistaPanel, pedidos: Ventas, produccion: Operaciones, compras: Operaciones, recetas: VistaRecetas,
};

export const routes: Routes = [
  { path: '', component: Tienda },
  { path: 'mi-cuenta', component: Tienda, data: { account: true } },
  { path: 'mi-cuenta/pedidos/:folio', component: Tienda, data: { account: true } },
  { path: 'pedido', component: Tienda, data: { checkout: true } },
  { path: 'acceso', component: AccesoPersonal },
  {
    path: 'operacion', component: MarcoOperativo, children: [
      { path: '', redirectTo: 'panel', pathMatch: 'full' },
      ...navegacion.map(module => ({
        path: module.path,
        ...(module.path === 'caja'
          ? { loadComponent: () => import('./pages/caja/caja').then(view => view.Caja) }
          : { component: views[module.path as keyof typeof views] ?? Catalogo }),
        data: { module: module.path, title: module.title, roles: module.roles },
      })),
    ],
  },
  { path: '**', redirectTo: '' },
];
