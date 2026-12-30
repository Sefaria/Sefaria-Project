import { createFileRoute } from "@tanstack/react-router";
import { settingsHead } from "~/lib/settings/pages";

export const Route = createFileRoute("/_settings/settings/library-assistant")({ head: () => settingsHead("library-assistant") });
