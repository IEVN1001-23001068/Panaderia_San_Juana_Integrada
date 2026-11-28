import { Aviso } from '../../core/aviso';
import { Component, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { Api, mensajeError } from '../../core/api';
import { inicioPorRol } from '../../core/navegacion';

@Component({
  imports: [Aviso, RouterLink, LucideAngularModule],
  templateUrl: './acceso.html',
  styleUrl: './acceso.css',
})
export class AccesoPersonal {
  private api = inject(Api);
  private router = inject(Router);
  readonly busy = signal(false);
  readonly error = signal('');

  async submit(event: Event) {
    event.preventDefault();
    if (this.busy()) return;
    const form = new FormData(event.currentTarget as HTMLFormElement);
    const correo = String(form.get('correo') ?? '');
    const clave = String(form.get('clave') ?? '');
    this.busy.set(true);
    this.error.set('');
    try {
      const account = await this.api.login(correo, clave);
      await this.router.navigate(['/operacion', inicioPorRol[account.rol]]);
    } catch (error) {
      this.error.set(mensajeError(error));
    } finally {
      this.busy.set(false);
    }
  }
}
