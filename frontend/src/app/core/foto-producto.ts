const catalogPhotos: Record<string, string> = {
  'concha tradicional': 'concha',
  bolillo: 'bolillo',
  'dona azucarada': 'dona',
  cuernito: 'cuernito',
  'oreja de hojaldre': 'oreja',
};

export function fotoProducto(id: number, name: string, uploaded: boolean): string {
  if (uploaded) return '/api/productos/' + id + '/imagen';
  const photo = catalogPhotos[name.trim().toLocaleLowerCase('es-MX')] ?? 'pan';
  return '/media/productos/' + photo + '.webp';
}
