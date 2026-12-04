import { BarraSuperior } from "@/components/BarraSuperior";
import { SessaoProvider } from "@/lib/sessao";

export default function LayoutApp({ children }: { children: React.ReactNode }) {
  return (
    <SessaoProvider>
      <BarraSuperior />
      {children}
    </SessaoProvider>
  );
}
