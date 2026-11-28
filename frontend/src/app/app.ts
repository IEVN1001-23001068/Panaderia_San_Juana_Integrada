import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterOutlet } from '@angular/router';
import { SwUpdate } from '@angular/service-worker';
import { Api } from './core/api';

interface SolicitudInstalacion extends Event {
  prompt(): Promise<{outcome: 'accepted' | 'dismissed'}>;
}

@Component({
  selector: 'app-root',
  imports: [RouterOutlet],
  templateUrl: './app.html',
})
export class App {
  readonly servidorDisponible = inject(Api).servidorDisponible;
  readonly enLinea = signal(navigator.onLine);
  readonly reconectado = signal(false);
  readonly pendiente = signal<SolicitudInstalacion | null>(null);
  readonly actualizacion = signal(false);
  private readonly standalone = window.matchMedia('(display-mode: standalone)');

  constructor() {
    const destroy = inject(DestroyRef);
    const listeners = new AbortController();
    const options = {signal: listeners.signal};
    window.addEventListener('offline', () => {
      this.enLinea.set(false);
      this.reconectado.set(false);
    }, options);
    window.addEventListener('online', () => {
      this.enLinea.set(true);
      this.reconectado.set(true);
    }, options);
    window.addEventListener('beforeinstallprompt', event => {
      if (this.standalone.matches) return;
      event.preventDefault();
      this.pendiente.set(event as SolicitudInstalacion);
    }, options);
    window.addEventListener('appinstalled', () => this.pendiente.set(null), options);
    this.standalone.addEventListener('change', event => {
      if (event.matches) this.pendiente.set(null);
    }, options);
    destroy.onDestroy(() => listeners.abort());

    const updates = inject(SwUpdate);
    if (updates.isEnabled) {
      updates.versionUpdates.pipe(takeUntilDestroyed(destroy)).subscribe(event => {
        if (event.type === 'VERSION_READY') this.actualizacion.set(true);
      });
    }
  }

  async instalar() {
    const prompt = this.pendiente();
    if (!prompt) return;
    this.pendiente.set(null);
    try {
      await prompt.prompt();
    } catch {
      // El navegador aún puede ofrecer la instalación en su propio menú.
    }
  }

  recargar() { window.location.reload(); }
}
