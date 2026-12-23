const ROTULO = /^(Art\.\s*\d+(?:[º°o])?(?:-[A-Z])?\.?|§\s*\d+(?:[º°o])?|Parágrafo único\.?)/u;

/** Separa o rótulo do dispositivo ("Art. 125.", "§ 1º", "Parágrafo único.") do texto que o segue. */
export function separarRotulo(texto: string): { rotulo: string; resto: string } {
  const m = texto.match(ROTULO);
  return m ? { rotulo: m[0], resto: texto.slice(m[0].length) } : { rotulo: "", resto: texto };
}
