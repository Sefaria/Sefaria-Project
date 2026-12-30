/**
 * What was typed on a setup step, so going back a step and forward again keeps it. In memory only, and forgotten when setup is left.
 *
 * @feature ACC-018 Developer settings: setting up
 */
import type { ProjectFormFields } from "./project-form";

export class SetupDrafts {
  project: ProjectFormFields | null = null;
  private labels = new Map<string, string>();

  keepProject(fields: ProjectFormFields | null) {
    this.project = fields;
  }
  keyLabel(projectId: string): string | undefined {
    return this.labels.get(projectId);
  }
  keepKeyLabel(projectId: string, label: string) {
    this.labels.set(projectId, label);
  }
  dropKeyLabel(projectId: string) {
    this.labels.delete(projectId);
  }
  clear() {
    this.project = null;
    this.labels.clear();
  }
}
