import { Component, computed, input, signal } from '@angular/core';

@Component({
  selector: 'san-paginador',
  templateUrl: './paginador.html',
})
export class Paginador {
  readonly total = input(0);
  readonly tamano = 25;
  readonly paginas = computed(() => Math.max(1, Math.ceil(this.total() / this.tamano)));
  private readonly seleccion = signal(1);
  readonly pagina = computed(() => Math.min(this.seleccion(), this.paginas()));
  readonly inicio = computed(() => (this.pagina() - 1) * this.tamano);
  readonly fin = computed(() => Math.min(this.inicio() + this.tamano, this.total()));

  cambiar(pagina: number) {
    this.seleccion.set(Math.max(1, Math.min(pagina, this.paginas())));
  }
}
