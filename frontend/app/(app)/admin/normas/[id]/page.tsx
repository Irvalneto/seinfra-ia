import type { Metadata } from "next";
import { RelatorioNorma } from "@/components/RelatorioNorma";

export const metadata: Metadata = { title: "Conferir norma" };

export default async function PaginaNormaEnviada({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <RelatorioNorma id={decodeURIComponent(id)} />;
}
