import { Suspense } from "react";
import { LeitorNorma } from "@/components/Acervo";

export default async function PaginaNorma({ params }: { params: Promise<{ norma: string }> }) {
  const { norma } = await params;
  return <main><Suspense><LeitorNorma normaId={decodeURIComponent(norma)} /></Suspense></main>;
}
