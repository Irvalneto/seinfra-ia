import type { Metadata } from "next";
import { AdminUsuarios } from "@/components/AdminUsuarios";

export const metadata: Metadata = { title: "Usuários" };

export default function PaginaUsuarios() {
  return <AdminUsuarios />;
}
