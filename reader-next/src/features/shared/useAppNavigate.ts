import { useRouter } from "@tanstack/react-router";
import { useCallback } from "react";
import { navigateInApp, type InAppDestination } from "~/lib/routing/in-app";

/** The router's useNavigate for the app's own pages: inside a Sefaria Social room the reader stays in it (lib/routing/in-app.ts). */
export function useAppNavigate(): (dest: InAppDestination) => void {
  const router = useRouter();
  return useCallback((dest: InAppDestination) => navigateInApp(router, dest), [router]);
}
