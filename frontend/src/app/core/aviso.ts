import { Component, effect, input, signal } from '@angular/core';

@Component({
  selector: 'san-aviso',
  templateUrl: './aviso.html',
})
export class Aviso {
  readonly tipo = input.required<'error' | 'success'>();
  readonly mensaje = input.required<string>();
  readonly cerrado = signal(false);

  constructor() {
    effect(onCleanup => {
      const texto = this.mensaje();
      this.cerrado.set(false);
      if (texto && this.tipo() === 'success') {
        const timer = window.setTimeout(() => this.cerrado.set(true), 5000);
        onCleanup(() => window.clearTimeout(timer));
      }
    });
  }
}
