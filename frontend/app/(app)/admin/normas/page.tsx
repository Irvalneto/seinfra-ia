import type { Metadata } from "next";
import { AdminNormas } from "@/components/AdminNormas";

export const metadata: Metadata = { title: "Normas enviadas" };

export default function PaginaNormasEnviadas() {
  return <AdminNormas />;
}
