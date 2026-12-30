import type { EndpointOverlay, RevisionContent } from '../../contracts';

/** An endpoint page's overlay (sidebar name, title and description over the API definition), empty when unset. */
export function emptyOverlay(content: RevisionContent): EndpointOverlay {
  return content.endpoint ?? { sidebarLabel: null, titleOverride: null, descriptionOverrideMd: null };
}
