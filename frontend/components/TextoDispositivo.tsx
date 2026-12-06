import { separarRotulo } from "@/lib/dispositivo";

/** Um parágrafo de norma com o rótulo ("Art. 125.", "§ 1º") destacado, como no texto compilado. */
export function TextoDispositivo({ texto }: { texto: string }) {
  const { rotulo, resto } = separarRotulo(texto);
  return <p>{rotulo && <strong>{rotulo}</strong>}{resto}</p>;
}
