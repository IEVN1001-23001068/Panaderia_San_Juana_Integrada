const fecha = new Intl.DateTimeFormat('es-MX', {
  dateStyle: 'medium',
  timeZone: 'UTC',
});

const fechaHora = new Intl.DateTimeFormat('es-MX', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'UTC',
  hourCycle: 'h23',
});

export function fechaLocal(valor: unknown, conHora = false): string {
  if (typeof valor !== 'string' || !valor) return '—';
  // La API entrega la fecha civil de León sin un desplazamiento de zona horaria.
  const instante = new Date(valor.length === 10 ? valor + 'T00:00:00Z' : valor + 'Z');
  if (Number.isNaN(instante.getTime())) return '—';
  return (conHora ? fechaHora : fecha).format(instante);
}
