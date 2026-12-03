"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useState } from "react";
import { SessionsStep } from "@/components/phase3/Phase3Sessions";
import { CopyButton } from "@/components/report/CopyButton";
import { useRouter } from "@/i18n/navigation";
import { ApiError } from "@/lib/api";
import {
  type BackendKind,
  type BackendStarted,
  type ConsentText,
  type Level,
  phase3,
  type VerifyStarted,
} from "@/lib/phase3";

type Step = "site" | "backends" | "sessions" | "consent";
const STEPS: Step[] = ["site", "backends", "sessions", "consent"];
const INPUT =
  "min-w-0 flex-1 rounded-xl border border-line bg-surface px-4 py-3 text-base outline-none focus:border-brand focus:bg-background";
const BUTTON =
  "rounded-xl bg-brand px-4 py-3 text-sm font-semibold text-brand-contrast hover:bg-brand-strong disabled:opacity-60";
/** DNS kaydı gösterildikten sonra "Kontrol et" bu kadar saniye kapalı kalır: kullanıcı kaydı
 * eklemeden ya da kayıt yayılmadan erken denemesin (backend ayrıca yetkili DNS sunucularına sorar,
 * önbellek kilitlenmesi olmaz; bkz. active/ownership/authdns.py). */
const DNS_WAIT_S = 30;
const SECONDARY =
  "rounded-xl border border-line px-4 py-3 text-sm font-semibold hover:border-brand hover:text-brand";

/** Faz 3 kurulumu: site sahipliği (DNS TXT) → isteğe bağlı backend kanıtı → test kapsamı (A ya
 * da A+B; A+B'de giriş erişimi) → tek ekranda onay (yazma seçenekleriyle). Tarama ortasında başka
 * bir şey sorulmaz (§10.2, PHASE3-ASAMA2 §2). */
export function Phase3Setup() {
  const t = useTranslations("Phase3");
  const [step, setStep] = useState<Step>("site");
  const [site, setSite] = useState<VerifyStarted | null>(null);
  const [tier, setTier] = useState<{ level: Level; setupId: string | null }>({
    level: "A",
    setupId: null,
  });
  const [unavailable, setUnavailable] = useState(false);

  if (unavailable) {
    return (
      <p className="rounded-2xl border border-line bg-surface p-6 text-center">
        {t("unavailable")}
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-2">
        <h1 className="text-3xl font-bold tracking-tight">{t("setup.title")}</h1>
        <p className="text-muted">{t("setup.intro")}</p>
      </header>
      <ol className="flex flex-wrap gap-2 text-sm" aria-label={t("setup.title")}>
        {STEPS.map((s, i) => (
          <li
            key={s}
            aria-current={s === step ? "step" : undefined}
            className={`rounded-full border px-3 py-1 ${s === step ? "border-brand text-brand" : "border-line text-muted"}`}
          >
            {t("setup.step", { n: i + 1 })}: {t(`setup.steps.${s}`)}
          </li>
        ))}
      </ol>
      {step === "site" && (
        <SiteStep
          onVerified={(v) => {
            setSite(v);
            setStep("backends");
          }}
          onUnavailable={() => setUnavailable(true)}
        />
      )}
      {step === "backends" && site && (
        <BackendsStep verificationId={site.verification_id} onDone={() => setStep("sessions")} />
      )}
      {step === "sessions" && site && (
        <SessionsStep
          verificationId={site.verification_id}
          onDone={(level, setupId) => {
            setTier({ level, setupId });
            setStep("consent");
          }}
        />
      )}
      {step === "consent" && site && (
        <ConsentStep
          verificationId={site.verification_id}
          level={tier.level}
          setupId={tier.setupId}
        />
      )}
    </div>
  );
}

function useErrorText() {
  const t = useTranslations("Phase3.setup.errors");
  return (code: string | null, fallback?: string) =>
    code && t.has(code) ? t(code) : (fallback ?? code ?? "");
}

function SiteStep({
  onVerified,
  onUnavailable,
}: {
  onVerified: (v: VerifyStarted) => void;
  onUnavailable: () => void;
}) {
  const t = useTranslations("Phase3.setup");
  const lang = useLocale();
  const errorText = useErrorText();
  const [origin, setOrigin] = useState("");
  const [started, setStarted] = useState<VerifyStarted | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [wait, setWait] = useState(0);

  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait((s) => s - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  async function start(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setStarted(await phase3.verifyStart(origin, lang));
      setWait(DNS_WAIT_S);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) onUnavailable();
      else setError(err instanceof ApiError ? err.message || err.code : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function check() {
    if (!started) return;
    setBusy(true);
    setError("");
    try {
      const result = await phase3.verifyCheck(started.verification_id, lang);
      if (result.status === "verified") onVerified(started);
      else setError(errorText(result.error));
    } catch (err) {
      setError(err instanceof ApiError ? err.message || err.code : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-line bg-background p-5">
      <form onSubmit={start} className="flex flex-col gap-2">
        <label htmlFor="p3-origin" className="text-sm font-medium">
          {t("originLabel")}
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="p3-origin"
            type="url"
            inputMode="url"
            autoComplete="url"
            required
            placeholder={t("originPlaceholder")}
            value={origin}
            onChange={(e) => setOrigin(e.target.value)}
            className={INPUT}
          />
          <button type="submit" disabled={busy || !origin} className={BUTTON}>
            {t("start")}
          </button>
        </div>
      </form>
      {started && (
        <div className="flex flex-col gap-3 rounded-xl bg-surface p-4">
          <h2 className="font-semibold">{t("dnsTitle")}</h2>
          <p className="text-sm text-muted">{t("dnsHelp")}</p>
          <RecordRow label={t("host")} value={started.dns_record.host} />
          <RecordRow label={t("type")} value={started.dns_record.type} />
          <RecordRow label={t("value")} value={started.dns_record.value} />
          <button type="button" onClick={check} disabled={busy || wait > 0} className={BUTTON}>
            {busy ? t("checking") : wait > 0 ? t("checkWait", { seconds: wait }) : t("check")}
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="text-sm text-sev-high">
          {error}
        </p>
      )}
    </section>
  );
}

function RecordRow({ label, value }: { label: string; value: string }) {
  const t = useTranslations("Phase3.setup");
  return (
    <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-3">
      <span className="shrink-0 text-xs font-medium text-muted sm:w-36">{label}</span>
      <code className="min-w-0 flex-1 rounded-lg bg-background px-3 py-2 font-mono text-xs break-all">
        {value}
      </code>
      <CopyButton text={value} label={t("copy")} copiedLabel={t("copied")} variant="outline" />
    </div>
  );
}

function BackendsStep({ verificationId, onDone }: { verificationId: string; onDone: () => void }) {
  const t = useTranslations("Phase3.setup");
  const [verified, setVerified] = useState<{ kind: BackendKind; ref: string }[]>([]);
  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-line bg-background p-5">
      <p className="text-sm text-muted">{t("backendsIntro")}</p>
      {verified.map((b) => (
        <p key={`${b.kind}:${b.ref}`} className="text-sm font-medium text-score-good">
          {t("backendVerified", {
            kind: b.kind === "supabase" ? "Supabase" : "Firebase",
            ref: b.ref,
          })}
        </p>
      ))}
      {(["supabase", "firebase"] as BackendKind[]).map((kind) => (
        <BackendForm
          key={kind}
          kind={kind}
          verificationId={verificationId}
          onVerified={(ref) => setVerified((v) => [...v, { kind, ref }])}
        />
      ))}
      <div className="flex gap-2">
        <button type="button" onClick={onDone} className={BUTTON}>
          {t("next")}
        </button>
        {verified.length === 0 && (
          <button type="button" onClick={onDone} className={SECONDARY}>
            {t("skipBackends")}
          </button>
        )}
      </div>
    </section>
  );
}

function BackendForm({
  kind,
  verificationId,
  onVerified,
}: {
  kind: BackendKind;
  verificationId: string;
  onVerified: (ref: string) => void;
}) {
  const t = useTranslations("Phase3.setup");
  const lang = useLocale();
  const errorText = useErrorText();
  const [ref, setRef] = useState("");
  const [anonKey, setAnonKey] = useState("");
  const [started, setStarted] = useState<BackendStarted | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function start(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setStarted(await phase3.backendStart(verificationId, kind, ref.trim(), lang));
    } catch (err) {
      setError(err instanceof ApiError ? err.message || err.code : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function check() {
    if (!started) return;
    setBusy(true);
    setError("");
    try {
      const result = await phase3.backendCheck(
        started.backend_verification_id,
        kind === "supabase" ? anonKey.trim() || null : null,
        lang,
      );
      if (result.status === "verified") {
        setDone(true);
        onVerified(started.ref);
      } else setError(errorText(result.error));
    } catch (err) {
      setError(err instanceof ApiError ? err.message || err.code : String(err));
    } finally {
      setBusy(false);
    }
  }

  if (done) return null;
  const inputId = `p3-${kind}`;
  return (
    <details className="rounded-xl border border-line p-4">
      <summary className="cursor-pointer font-semibold">{t(kind)}</summary>
      <form onSubmit={start} className="mt-3 flex flex-col gap-2">
        <label htmlFor={inputId} className="text-sm">
          {t(kind === "supabase" ? "supabaseRef" : "firebaseId")}
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id={inputId}
            value={ref}
            onChange={(e) => setRef(e.target.value)}
            className={INPUT}
            required
          />
          <button type="submit" disabled={busy || !ref} className={SECONDARY}>
            {t("addBackend")}
          </button>
        </div>
      </form>
      {started && (
        <div className="mt-3 flex flex-col gap-3">
          {started.instructions.sql && (
            <>
              <p className="text-sm">{t("supabaseSql")}</p>
              <pre className="overflow-auto rounded-lg bg-surface p-3 font-mono text-xs whitespace-pre-wrap">
                {started.instructions.sql}
              </pre>
              <label htmlFor={`${inputId}-key`} className="text-sm">
                {t("anonKey")}
              </label>
              <input
                id={`${inputId}-key`}
                value={anonKey}
                onChange={(e) => setAnonKey(e.target.value)}
                autoComplete="off"
                spellCheck={false}
                className={INPUT}
              />
            </>
          )}
          {started.instructions.proof_url && started.instructions.proof_value && (
            <>
              <p className="text-sm">{t("firebaseFile")}</p>
              <RecordRow label="URL" value={started.instructions.proof_url} />
              <RecordRow label={t("value")} value={started.instructions.proof_value} />
              <p className="text-xs text-muted">{t("firebaseHint")}</p>
            </>
          )}
          <button type="button" onClick={check} disabled={busy} className={BUTTON}>
            {busy ? t("checking") : t("check")}
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="mt-2 text-sm text-sev-high">
          {error}
        </p>
      )}
    </details>
  );
}

function ConsentStep({
  verificationId,
  level,
  setupId,
}: {
  verificationId: string;
  level: Level;
  setupId: string | null;
}) {
  const t = useTranslations("Phase3.setup");
  const lang = useLocale();
  const router = useRouter();
  const [text, setText] = useState<ConsentText | null>(null);
  const [writes, setWrites] = useState<Record<string, boolean>>({});
  const [accepted, setAccepted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    phase3
      .consent(lang)
      .then((data) => {
        setText(data);
        setWrites(Object.fromEntries(data.write_options.map((o) => [o.key, o.default])));
      })
      .catch((err) => setError(err instanceof ApiError ? err.message || err.code : String(err)));
  }, [lang]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!text) return;
    setBusy(true);
    setError("");
    try {
      const { scan_id } = await phase3.createScan(
        {
          verification_id: verificationId,
          consent: true,
          consent_text_version: Number(text.version),
          write_baas: Boolean(writes.write_baas),
          write_api: Boolean(writes.write_api),
          level,
          ...(setupId ? { session_setup_id: setupId } : {}),
        },
        lang,
      );
      router.push(`/phase3/report/${scan_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message || err.code : String(err));
      setBusy(false);
    }
  }

  if (!text) return error ? <p role="alert">{error}</p> : null;
  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-4 rounded-2xl border border-line bg-background p-5"
    >
      <h2 className="text-xl font-semibold">{text.title}</h2>
      <p className="text-sm text-muted">{t("consentHelp")}</p>
      <div className="flex max-h-80 flex-col gap-3 overflow-auto rounded-xl bg-surface p-4 text-sm leading-relaxed">
        {text.body.map((paragraph) => (
          <p key={paragraph}>{paragraph}</p>
        ))}
      </div>
      <fieldset className="flex flex-col gap-3">
        {text.write_options.map((option) => (
          <label
            key={option.key}
            className="flex items-start gap-3 rounded-xl border border-line p-3"
          >
            <input
              type="checkbox"
              className="mt-1"
              checked={Boolean(writes[option.key])}
              onChange={(e) => setWrites((w) => ({ ...w, [option.key]: e.target.checked }))}
            />
            <span className="flex flex-col gap-1">
              <span className="font-medium">{option.label}</span>
              <span className="text-xs text-muted">{option.description}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <label className="flex items-start gap-3 font-medium">
        <input
          type="checkbox"
          className="mt-1"
          checked={accepted}
          onChange={(e) => setAccepted(e.target.checked)}
          required
        />
        <span>{text.accept}</span>
      </label>
      <button type="submit" disabled={!accepted || busy} className={BUTTON}>
        {busy ? t("starting") : t("startScan")}
      </button>
      {error && (
        <p role="alert" className="text-sm text-sev-high">
          {error}
        </p>
      )}
    </form>
  );
}
