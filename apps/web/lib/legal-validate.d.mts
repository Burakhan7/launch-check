export function validateLegal(
  legal: unknown,
  opts?: { messages?: Record<string, unknown>; contactEmail?: string; strict?: boolean },
): string[];
