import type { Gates, SurfaceHost, SurfaceMap, SurfaceOutcome } from "./api";

function seen(): SurfaceOutcome {
  return { kind: "not_checked", key: "seen_only", safe: false };
}

/** Örnek rapor gibi `surface` taşımayan eski yükler: kapılar salt görünüşe çevrilir. */
export function surfaceFromGates(gates: Gates | undefined, site: string): SurfaceMap | null {
  if (!gates?.total) return null;
  const origin = site.replace(/\/$/, "");
  const hosts = new Map<string, SurfaceHost>();

  function host(url: string, source: string): SurfaceHost {
    const current = hosts.get(url);
    if (current) {
      if (!current.sources.includes(source)) current.sources.push(source);
      return current;
    }
    const created: SurfaceHost = {
      origin: url,
      sources: [source],
      endpoints: [],
      vendor_summary: null,
      status: seen(),
      admin_note: null,
      gaps: [],
      alive: null,
      clients: [],
    };
    hosts.set(url, created);
    return created;
  }

  for (const endpoint of gates.api_endpoints ?? []) {
    const url = endpoint.host.includes("://") ? endpoint.host : `https://${endpoint.host}`;
    host(url || origin, "page_request").endpoints.push({
      method: endpoint.method,
      path_template: endpoint.path,
      source: "page_request",
      outcome: seen(),
    });
  }
  const projects = gates.supabase?.projects ?? [];
  projects.forEach((project, index) => {
    const row = host(project, "detection");
    if (index === 0) {
      const tables = gates.supabase?.tables?.length ?? 0;
      const buckets = gates.supabase?.buckets?.length ?? 0;
      if (tables || buckets) row.vendor_summary = { tables, buckets };
    }
  });
  for (const project of gates.firebase?.projects ?? []) {
    const url = project.includes("://") ? project : `https://${project}.firebaseio.com`;
    host(url, "detection");
  }
  const pages = gates.admin_unverified ?? [];
  if (pages.length > 0) {
    host(origin, "page_request").admin_note = {
      page: pages.join(", "),
      method: null,
      path: null,
      looked: false,
    };
  }
  const list = [...hosts.values()].filter(
    (row) => row.endpoints.length > 0 || row.vendor_summary || row.admin_note,
  );
  return list.length ? { mode: "observed", hosts: list } : null;
}
