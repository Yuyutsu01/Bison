/** Segments the strategy builder can trade: no individual F&O contracts. */
export const BUILDER_SEGMENTS = ['EQ', 'INDEX'] as const;

export interface InstrumentQuery {
  q?: string;
  segment?: string;
  limit?: number;
}

/** Query params for GET /instruments; `segment` accepts a list sent as "EQ,INDEX". */
export function instrumentQuery(params: {
  q?: string;
  segment?: string | readonly string[];
  limit?: number;
}): InstrumentQuery {
  const { segment, ...rest } = params;
  const out: InstrumentQuery = { ...rest };
  if (segment !== undefined) out.segment = Array.isArray(segment) ? segment.join(',') : (segment as string);
  return out;
}

/** Builder search: EQ/INDEX only, 12 hits for a query, the default list otherwise. */
export function builderSearchParams(query: string): InstrumentQuery {
  const q = query.trim();
  return instrumentQuery(q ? { q, segment: BUILDER_SEGMENTS, limit: 12 } : { segment: BUILDER_SEGMENTS });
}
