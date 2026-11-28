import { Rol } from './api';

const all: Rol[] = ['Administrador', 'Panadero', 'Vendedor'];
const admin: Rol[] = ['Administrador'];
const production: Rol[] = ['Administrador', 'Panadero'];
const sales: Rol[] = ['Administrador', 'Vendedor'];

export const navegacion = [
  { path: 'panel', title: 'Panel administrativo', icon: 'layout-dashboard', roles: admin, group: 'General' },
  { path: 'pedidos', title: 'Ventas y pedidos', icon: 'shopping-bag', roles: sales, group: 'Operación' },
  { path: 'caja', title: 'Caja y cierre de turno', icon: 'wallet', roles: sales, group: 'Operación' },
  { path: 'agenda', title: 'Agenda de recolección', icon: 'clock-3', roles: admin, group: 'Operación' },
  { path: 'produccion', title: 'Producción', icon: 'flame', roles: all, group: 'Operación' },
  { path: 'ingredientes', title: 'Ingredientes e inventario', icon: 'boxes', roles: production, group: 'Operación' },
  { path: 'inventario-pan', title: 'Inventario de pan', icon: 'package', roles: all, group: 'Operación' },
  { path: 'recetas', title: 'Recetas y simulador', icon: 'book-open', roles: production, group: 'Operación' },
  { path: 'compras', title: 'Compras y abastecimiento', icon: 'truck', roles: admin, group: 'Operación' },
  { path: 'productos', title: 'Productos', icon: 'croissant', roles: all, group: 'Administración' },
  { path: 'finanzas', title: 'Gastos y finanzas', icon: 'wallet', roles: admin, group: 'Administración' },
  { path: 'costos', title: 'Análisis de costos', icon: 'calculator', roles: admin, group: 'Administración' },
  { path: 'proveedores', title: 'Proveedores', icon: 'package', roles: admin, group: 'Administración' },
  { path: 'clientes', title: 'Clientes', icon: 'users', roles: sales, group: 'Administración' },
  { path: 'usuarios', title: 'Usuarios y permisos', icon: 'shield-check', roles: admin, group: 'Administración' },
];

export const inicioPorRol = { Administrador: 'panel', Panadero: 'produccion', Vendedor: 'pedidos' };
