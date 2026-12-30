export interface Json { type: string; attrs?: Record<string, any>; content?: Json[]; marks?: { type: string; attrs?: Record<string, any> }[]; text?: string }
export interface Sheet {
  schemaVersion: 2; id: number; revision: number; title: string; summary: string; status: string; noindex: boolean;
  author: { id: number | null; name: string; url: string; image: string };
  /** People other than the owner who added blocks, by user id. */
  contributors: Record<string, { name: string; url: string }>;
  topics: { slug: string; en: string; he: string }[];
  collection: { slug: string; name: string } | null;
  dateCreated: string | null; datePublished: string | null; dateModified: string | null;
  nextNode: number; doc: Json;
}
