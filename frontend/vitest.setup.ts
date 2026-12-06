import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { nav } from "./tests/navegacao";

afterEach(() => cleanup());

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: nav.replace, push: nav.push, refresh: nav.refresh, back: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => nav.caminho,
  useSearchParams: () => nav.busca,
  useParams: () => ({}),
}));
