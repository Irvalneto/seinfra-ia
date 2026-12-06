const dia = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** "Hoje", "Ontem" ou dd/mm/aaaa, no fuso do navegador. */
export function rotuloDia(iso: string, hoje: Date = new Date()): string {
  const d = new Date(iso);
  const dif = Math.round((dia(hoje) - dia(d)) / 86_400_000);
  if (dif === 0) return "Hoje";
  if (dif === 1) return "Ontem";
  return formatarData(iso);
}

export function formatarData(iso: string): string {
  return new Date(iso).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric" });
}
