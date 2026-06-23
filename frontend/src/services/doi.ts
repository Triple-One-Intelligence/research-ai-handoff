// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

/** True for resolvable DOIs (always "10.<registrant>/<suffix>"). Publications
 *  without a DOI carry their internal node id (e.g. "pure:<uuid>") in the doi
 *  field as a row key; those must never be turned into doi.org links. */
export function isRealDoi(value: string | null | undefined): boolean {
  return typeof value === 'string' && /^10\.\d{4,9}\//.test(value);
}
