import { afterNextRender, Component, computed, DestroyRef, effect, ElementRef, inject, Injector, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { Api, Rol } from '../../core/api';
import { inicioPorRol, navegacion } from '../../core/navegacion';

@Component({
  imports: [RouterLink, RouterLinkActive, RouterOutlet, LucideAngularModule],
  templateUrl: './marco-operativo.html',
})
export class MarcoOperativo {
  readonly api = inject(Api);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  private readonly injector = inject(Injector);
  private readonly botonAbrir = viewChild<ElementRef<HTMLButtonElement>>('abrir');
  private readonly botonCerrar = viewChild<ElementRef<HTMLButtonElement>>('cerrar');
  readonly menu = signal(false);
  readonly current = signal(this.route.firstChild?.snapshot);
  readonly title = computed(() => this.current()?.data['title'] ?? 'Operación');
  readonly groups = ['General', 'Operación', 'Administración'];

  constructor() {
    this.router.events.pipe(takeUntilDestroyed(inject(DestroyRef))).subscribe(event => {
      if (event instanceof NavigationEnd) this.current.set(this.route.firstChild?.snapshot);
    });
    effect(() => {
      if (this.api.restoring()) return;
      const account = this.api.account();
      const roles: Rol[] | undefined = this.current()?.data['roles'];
      if (!account) void this.router.navigate(['/acceso']);
      else if (roles && !roles.includes(account.rol)) void this.router.navigate(['/operacion', inicioPorRol[account.rol]]);
    });
  }

  abrirMenu() {
    this.menu.set(true);
    afterNextRender(() => this.botonCerrar()?.nativeElement.focus(), {injector: this.injector});
  }

  cerrarMenu() {
    if (!this.menu()) return;
    this.menu.set(false);
    this.botonAbrir()?.nativeElement.focus();
  }

  links(group: string) {
    const role = this.api.account()?.rol;
    return navegacion.filter(item => item.group === group && role && item.roles.includes(role));
  }
  movil(role: Rol) {
    const destinos = {
      Administrador: ['pedidos', 'clientes', 'inventario-pan', 'finanzas'],
      Vendedor: ['pedidos', 'caja', 'clientes', 'inventario-pan'],
      Panadero: ['produccion', 'recetas', 'ingredientes', 'inventario-pan'],
    };
    const nombres: Record<string, string> = {
      pedidos:'Pedidos', clientes:'Clientes', 'inventario-pan':'Inventario', finanzas:'Finanzas',
      caja:'Caja', produccion:'Tandas', recetas:'Recetas', ingredientes:'Insumos',
    };
    return destinos[role].map(path => {
      const item = navegacion.find(destino => destino.path === path)!;
      return {...item, corto:nombres[path]};
    });
  }
  home(role: Rol) { return inicioPorRol[role]; }
  async logout() {
    try { await this.api.logout(); } catch { /* The local session is cleared even if connectivity is lost. */ }
    await this.router.navigate(['/acceso']);
  }
}
