/**
 * What the settings page shows for its second tab: Developer Settings, with the signed-in reader's picture. Apart from
 * DeveloperSettings so that Storybook, which has no server functions, can show that one.
 *
 * @feature ACC-018 Developer settings: setting up
 */
import { useViewer } from "~/features/auth/viewer";
import { DeveloperSettings, type DeveloperTabProps } from "./DeveloperSettings";

export type { DeveloperState, DeveloperTabProps } from "./DeveloperSettings";

export const DeveloperTab = (props: DeveloperTabProps) => <DeveloperSettings {...props} imageUrl={useViewer()?.imageUrl} />;
