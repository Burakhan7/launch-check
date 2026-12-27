"use client";

import { useTranslations } from "next-intl";
import { Link } from "@/i18n/navigation";
import type { SurfaceAdminNote, SurfaceCross, SurfaceMap, SurfaceOutcome } from "@/lib/api";

function hostLabel(origin: string): string {
  try {
    return new URL(origin).host;
  } catch {
    return origin.replace(/^https?:\/\//, "");
  }
}

function phrase(t: ReturnType<typeof useTranslations>, outcome: SurfaceOutcome): string {
  if (outcome.kind === "tested") {
    if (outcome.key === "no_auth_list") return t("outcome.no_auth_list");
    if (outcome.key === "db_error_leak") return t("outcome.db_error_leak");
    if (outcome.key === "lock_missing_one") return t("outcome.lock_missing_one");
  }
  if (outcome.key === "ownership_missing") return t("reason.ownership_missing");
  if (outcome.key === "session_not_given") return t("reason.session_not_given");
  if (outcome.key === "seen_only") return t("reason.seen_only");
  if (outcome.key === "names_only") return t("reason.names_only");
  if (outcome.key === "second_host") return t("reason.second_host");
  if (outcome.key === "apk_static") return t("reason.apk_static");
  if (outcome.key === "untested_part") return t("reason.untested_part");
  return t("reason.no_listed_result");
}

function OutcomeText({ outcome }: { outcome: SurfaceOutcome }) {
  const t = useTranslations("Surface");
  const text = phrase(t, outcome);
  if (outcome.check_id) {
    return (
      <a href={`#finding-${outcome.check_id}`} className="underline-offset-2 hover:underline">
        {text}
      </a>
    );
  }
  return <span>{text}</span>;
}

function sourceLabel(t: ReturnType<typeof useTranslations>, source: string): string {
  if (source === "page_request") return t("source.page_request");
  if (source === "js_bundle") return t("source.js_bundle");
  if (source === "source_map") return t("source.source_map");
  if (source === "manifest") return t("source.manifest");
  if (source === "client_calls") return t("source.client_calls");
  if (source === "certificate") return t("source.certificate");
  return t("source.detection");
}

function vendorLine(
  t: ReturnType<typeof useTranslations>,
  summary: Record<string, number>,
): string {
  const parts: string[] = [];
  if (summary.tables) parts.push(t("tables", { count: summary.tables }));
  if (summary.buckets) parts.push(t("buckets", { count: summary.buckets }));
  if (summary.rpcs) parts.push(t("rpcs", { count: summary.rpcs }));
  if (summary.collections) parts.push(t("collections", { count: summary.collections }));
  return parts.join(", ");
}

function AdminLines({ note }: { note: SurfaceAdminNote }) {
  const t = useTranslations("Surface");
  const lock =
    note.path && note.method
      ? t(note.looked ? "adminLockLooked" : "adminLockMissed", {
          method: note.method,
          path: note.path,
        })
      : t("adminLockUnknown");
  return (
    <div className="flex flex-col gap-1 rounded-xl bg-background px-3 py-2 text-sm">
      <p>{t("adminPage", { page: note.page })}</p>
      <p>{lock}</p>
    </div>
  );
}

/** Ortak tarama API modundaysa taranan şey bir site değil, APK'nın sunucusudur. */
function clientBadge(
  t: ReturnType<typeof useTranslations>,
  clients: string[] | undefined,
  api: boolean,
) {
  const label = clients?.[0];
  if (label !== "web" && label !== "apk" && label !== "both") return null;
  const key = api && label !== "apk" ? `clientApi.${label}` : `client.${label}`;
  return (
    <span className="w-fit rounded-full bg-surface-strong px-2 py-0.5 text-xs font-medium">
      {t(key)}
    </span>
  );
}

function crossText(
  t: ReturnType<typeof useTranslations>,
  item: SurfaceCross,
  api: boolean,
): string {
  const group = api ? "crossApi" : "cross";
  if (item.key === "env_mismatch") {
    return t(`${group}.env_mismatch`, {
      web_host: item.web_host ?? "",
      apk_host: item.apk_host ?? "",
    });
  }
  if (item.key === "secret_only") {
    const side = item.client === "apk" ? "apk" : "web";
    const shortKey = api && side === "web" ? "clientShortApi.web" : `clientShort.${side}`;
    return t("cross.secret_only", {
      service: item.service ?? item.kind ?? "",
      client: t(shortKey),
    });
  }
  if (item.key === "apk_only") {
    if (item.host) {
      return t(`${group}.apk_only_host`, { count: item.count ?? 0, host: item.host });
    }
    return t(`${group}.apk_only`, { count: item.count ?? 0 });
  }
  return t(`${group}.shared_backend`, { host: item.host ?? "" });
}

function joinedMap(surface: SurfaceMap): boolean {
  return (
    (surface.cross?.length ?? 0) > 0 ||
    surface.hosts.some((row) => row.clients.includes("apk") || row.clients.includes("both"))
  );
}

/** Faz 1, 2 ve 3 raporlarında aynı arka yüz haritası. Kart düzeni yatay kaydırma istemez. */
export function BackendSurfaceMap({ surface }: { surface: SurfaceMap }) {
  const t = useTranslations("Surface");
  if (surface.hosts.length === 0) return null;
  const joined = joinedMap(surface);
  const api = surface.partner_mode === "api";
  return (
    <section id="gates" className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-xl font-semibold">{t("title")}</h2>
        <p className="text-sm text-muted">{t("intro")}</p>
        {surface.cross?.map((item) => (
          <p
            key={`${item.key}-${item.host ?? ""}-${item.kind ?? ""}-${item.apk_host ?? ""}`}
            className={`rounded-xl border px-3 py-2 text-sm ${
              item.key === "env_mismatch" ? "border-score-bad" : "border-line"
            }`}
          >
            {crossText(t, item, api)}
          </p>
        ))}
        {surface.headline && surface.headline.unlinked > 0 && (
          <p className="text-sm">
            {t("headline", {
              count: surface.headline.unlinked,
              sensitive: surface.headline.sensitive,
            })}
          </p>
        )}
        {surface.file_signals && surface.file_signals.length > 0 && (
          <p className="text-sm text-muted">
            {t("fileSignals", { names: surface.file_signals.join(", ") })}
          </p>
        )}
        {surface.offsite
          ?.filter((item) => !surface.hosts.some((row) => hostLabel(row.origin) === item.host))
          .map((item) => (
            <p key={item.host} className="text-sm">
              {t("offsite", { host: item.host })}
            </p>
          ))}
      </div>
      <ul className="flex flex-col gap-4">
        {surface.hosts.map((row) => (
          <li
            key={row.origin}
            className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4"
          >
            <div className="flex flex-col gap-0.5">
              {joined && clientBadge(t, row.clients, api)}
              <p className="font-semibold break-all">{hostLabel(row.origin)}</p>
              <p className="text-xs text-muted">
                {row.sources.map((source) => sourceLabel(t, source)).join(" · ")}
              </p>
            </div>
            {row.vendor_summary && <p className="text-sm">{vendorLine(t, row.vendor_summary)}</p>}
            {row.endpoints.length > 0 && (
              <ul className="flex flex-col gap-2">
                {row.endpoints.map((endpoint) => (
                  <li
                    key={`${endpoint.method} ${endpoint.path_template}`}
                    className="flex flex-col gap-0.5 text-sm"
                  >
                    <span className="font-mono text-xs break-all">
                      {endpoint.method ? `${endpoint.method} ` : ""}
                      {endpoint.path_template}
                    </span>
                    {joined &&
                      endpoint.clients &&
                      endpoint.clients[0] !== row.clients[0] &&
                      clientBadge(t, endpoint.clients, api)}
                    {endpoint.outcome && endpoint.outcome.key !== "apk_static" && (
                      <OutcomeText outcome={endpoint.outcome} />
                    )}
                  </li>
                ))}
              </ul>
            )}
            {/* APK'dan gelen her satırda aynı cümleyi tekrarlamak yerine sunucu başına bir kez */}
            {row.endpoints.some((endpoint) => endpoint.outcome?.key === "apk_static") && (
              <p className="text-sm text-muted">{t("reason.apk_static")}</p>
            )}
            {row.admin_note && <AdminLines note={row.admin_note} />}
            {row.gaps.map((gap) => (
              <p key={gap.key} className="text-sm text-muted">
                <OutcomeText outcome={gap} />
              </p>
            ))}
            {row.status.key === "second_host" && (
              <p className="text-sm text-muted">
                {row.alive === true ? t("aliveUp") : t("aliveUnknown")}
              </p>
            )}
            {row.endpoints.some(
              (endpoint) =>
                endpoint.outcome?.kind === row.status.kind &&
                endpoint.outcome.key === row.status.key,
            ) ||
            (row.status.key === "apk_static" && row.endpoints.length > 0) ? null : (
              <p className="text-sm">
                <OutcomeText outcome={row.status} />
              </p>
            )}
            {row.status.kind !== "tested" &&
              row.status.key !== "apk_static" &&
              (surface.mode === "observed" ? (
                <p className="text-sm">
                  <Link
                    href={`/phase3?site=${encodeURIComponent(row.origin)}`}
                    className="font-semibold text-brand"
                  >
                    {row.status.key === "second_host" ? t("secondHostInvite") : t("phase3Invite")}
                  </Link>
                </p>
              ) : (
                <p className="text-sm text-brand">
                  {row.status.key === "second_host" ? t("secondHostInvite") : t("verifyInvite")}
                </p>
              ))}
          </li>
        ))}
      </ul>
    </section>
  );
}
