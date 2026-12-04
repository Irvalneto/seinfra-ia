import type { Metadata } from "next";
import { ListaNormas } from "@/components/Acervo";

export const metadata: Metadata = { title: "Acervo" };

export default function PaginaAcervo() {
  return <main><ListaNormas /></main>;
}
