import type { DeveloperState } from "~/lib/settings/developer/api";

export interface DeveloperTabProps {
  initial: DeveloperState | null;
  projectId: string | null;
  account: { email: string; fullName: string };
  onProjectChange: (id: string | null) => void;
  onSessionEnded: () => void;
  homeSignal: number;
}

/** Placeholder: the developer tab's own module replaces this file. */
export function DeveloperTab({ projectId, homeSignal }: DeveloperTabProps) {
  return <div data-developer-tab="" data-project={projectId ?? ""} data-home-signal={homeSignal} />;
}
