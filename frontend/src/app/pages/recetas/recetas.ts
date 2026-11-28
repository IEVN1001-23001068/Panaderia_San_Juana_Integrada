import { Aviso } from '../../core/aviso';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { LucideAngularModule } from 'lucide-angular';
import { Api, Producto, Receta, Fila, Simulacion, mensajeError } from '../../core/api';

@Component({
  imports: [Aviso, FormsModule, LucideAngularModule],
  templateUrl: './recetas.html',
})
export class VistaRecetas {
  private api = inject(Api);
  readonly admin = this.api.account()?.rol === 'Administrador';
  readonly recipes = signal<Receta[]>([]);
  readonly active = signal<Receta | null>(null);
  readonly result = signal<Simulacion | null>(null);
  readonly ingredients = signal<Fila[]>([]);
  readonly products = signal<Producto[]>([]);
  readonly error = signal('');
  readonly busy = signal(false);
  quantity = Number;
  readonly editing = signal(false);
  baseRecipe: Receta | null = null;
  product: number | null = null;
  yieldCount: number | null = null;
  overhead: number | null = 0;
  nuevo = {nombre:'', descripcion:'', precio:null as number | null};
  pieces = 8;
  items: { ingrediente_id: number | null; cantidad: number | null }[] = [];

  constructor() { void this.load(); }
  async load() {
    try {
      const data = await this.api.list<Receta>('recetas');
      this.recipes.set(data);
      this.choose(data.find(recipe => recipe.producto_id === this.active()?.producto_id) ?? data[0] ?? null);
    } catch (error) { this.error.set(mensajeError(error)); }
  }
  choose(recipe: Receta | null) { this.active.set(recipe); this.result.set(null); }
  async open(recipe: Receta | null = null) {
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set('');
    try {
      const [products, ingredients] = await Promise.all([this.api.list<Producto>('productos'),this.api.list('ingredientes')]);
      this.products.set(products);
      this.ingredients.set(ingredients);
      this.baseRecipe = recipe;
      this.product = recipe?.producto_id ?? null;
      this.yieldCount = recipe?.rendimiento ?? null;
      this.overhead = recipe ? Number(recipe.indirectos) : null;
      this.items = recipe?.ingredientes.map(item => ({
        ingrediente_id: item.ingrediente_id, cantidad: Number(item.cantidad),
      })) ?? [];
      this.nuevo = {nombre:'', descripcion:'', precio:null};
      this.editing.set(true);
    } catch (error) { this.error.set(mensajeError(error)); } finally { this.busy.set(false); }
  }
  async save() {
    if (this.busy() || !this.items.length) return;
    this.busy.set(true);
    this.error.set('');
    try {
      const saved = await this.api.post<{id: number}>('recetas', {producto_id:this.product, receta_base_id:this.baseRecipe?.id, producto_nuevo:this.product === 0 ? this.nuevo : undefined, rendimiento:this.yieldCount,
        indirectos:this.overhead, ingredientes:this.items});
      this.editing.set(false);
      await this.load();
      const updated = this.recipes().find(recipe => recipe.id === saved.id);
      if (updated) this.choose(updated);
    } catch (error) { this.error.set(mensajeError(error)); } finally { this.busy.set(false); }
  }
  async simulate(id: number) {
    this.busy.set(true);
    this.error.set('');
    this.result.set(null);
    try {
      const result = await this.api.post<Simulacion>('recetas/' + id + '/simular', {piezas:this.pieces});
      if (this.active()?.id === id) this.result.set(result);
    } catch (error) { this.error.set(mensajeError(error)); } finally { this.busy.set(false); }
  }
}
