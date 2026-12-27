"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { CopyButton } from "@/components/report/CopyButton";
import { ApiError } from "@/lib/api";
import {
  AUTO_CHECK,
  detectPlatform,
  foundValue,
  hostOf,
  methodError,
  methodsFor,
  nextCheckDelayS,
  type OwnershipMethod,
  type Platform,
  rememberedVerification,
  rememberVerification,
  siteFromQuery,
} from "@/lib/ownership";
import { type CheckResult, phase3, type VerifyStarted } from "@/lib/phase3";

const BUTTON =
  "inline-flex items-center justify-center gap-2 rounded-xl bg-brand px-4 py-3 text-sm font-semibold text-brand-contrast transition hover:bg-brand-strong disabled:opacity-60";
const SECONDARY =
  "inline-flex items-center justify-center gap-2 rounded-xl border border-line px-4 py-2.5 text-sm font-semibold transition hover:border-brand hover:text-brand disabled:opacity-60";
const FILE_SUGGESTION = "public/.well-known/launchcheck.txt";

type CheckState = "idle" | "checking" | "verified";

/** Faz 3, 1. adım: site sahipliği. Üç yol aynı token'ı kullanır (AI prompt'u dosya + etiketi
 * birlikte ekletir); kullanıcı birini yapar, sayfa kendisi kontrol eder. Rakiplerdeki (Detectify,
 * Invicti, Astra) "yöntem kartları + adım adım talimat + otomatik kontrol" düzeni. */
export function OwnershipStep({
  onVerified,
  onUnavailable,
}: {
  onVerified: (v: VerifyStarted) => void;
  onUnavailable: () => void;
}) {
  const t = useTranslations("Phase3.ownership");
  const tErr = useTranslations("Phase3.setup.errors");
  const lang = useLocale();
  const [origin, setOrigin] = useState("");
  const [started, setStarted] = useState<VerifyStarted | null>(null);
  const [method, setMethod] = useState<OwnershipMethod>("ai");
  const [state, setState] = useState<CheckState>("idle");
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<CheckResult | null>(null);
  const [busy, setBusy] = useState(false);
  // Sekme arka plandayken otomatik kontrol bekler: kontrol sınırını boşa harcamasın
  const [visible, setVisible] = useState(true);
  const [error, setError] = useState("");
  const verifiedRef = useRef(onVerified);

  useEffect(() => {
    verifiedRef.current = onVerified;
  }, [onVerified]);

  // Rapordaki "doğrula" linki adresi ?site= ile taşır
  useEffect(() => {
    const id = setTimeout(() => {
      const site = siteFromQuery(window.location.search);
      if (site) setOrigin((current) => current || site);
    }, 0);
    return () => clearTimeout(id);
  }, []);

  const check = useCallback(
    async (auto: boolean) => {
      if (!started) return;
      setState("checking");
      setError("");
      try {
        const next = await phase3.verifyCheck(started.verification_id, lang);
        setResult(next);
        setState(next.status === "verified" ? "verified" : "idle");
        if (next.status === "expired") setAttempt(AUTO_CHECK.maxAttempts);
      } catch (err) {
        setState("idle");
        setError(err instanceof ApiError ? err.message || err.code : String(err));
        // Sınır dolduysa otomatik kontrolü durdur, kullanıcı elle dener
        if (err instanceof ApiError && err.status === 429) setAttempt(AUTO_CHECK.maxAttempts);
      }
      if (auto) setAttempt((n) => n + 1);
    },
    [started, lang],
  );

  useEffect(() => {
    const update = () => setVisible(document.visibilityState !== "hidden");
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  useEffect(() => {
    if (!started || state !== "idle" || !visible) return;
    const delay = nextCheckDelayS(attempt);
    if (delay === null) return;
    const id = setTimeout(() => void check(true), delay * 1000);
    return () => clearTimeout(id);
  }, [started, state, attempt, check, visible]);

  async function start(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      // Aynı adres için önceki doğrulama: değer (token) değişmez, dosya yeniden yazılmaz
      const data = await phase3.verifyStart(origin, lang, rememberedVerification(origin));
      rememberVerification(data.origin, data.verification_id);
      setStarted(data);
      setMethod("ai");
      setAttempt(0);
      if (data.status === "verified") {
        setResult({ status: "verified", error: null, method: data.method ?? null });
        setState("verified");
      } else {
        setResult(null);
        setState("idle");
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) onUnavailable();
      else setError(err instanceof ApiError ? err.message || err.code : String(err));
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    setStarted(null);
    setResult(null);
    setError("");
    setState("idle");
  }

  if (!started) {
    return (
      <section className="flex flex-col gap-5 rounded-3xl border border-line bg-background p-5 sm:p-7">
        <div className="flex flex-col gap-1.5">
          <h2 className="text-xl font-semibold tracking-tight">{t("siteTitle")}</h2>
          <p className="text-sm text-muted">{t("siteHelp")}</p>
        </div>
        <form onSubmit={start} className="flex flex-col gap-3 sm:flex-row">
          <label htmlFor="p3-origin" className="sr-only">
            {t("siteLabel")}
          </label>
          <div className="flex min-w-0 flex-1 items-center gap-2 rounded-xl border border-line bg-surface px-4 focus-within:border-brand focus-within:bg-background">
            <GlobeIcon />
            <input
              id="p3-origin"
              type="url"
              inputMode="url"
              autoComplete="url"
              required
              placeholder={t("sitePlaceholder")}
              value={origin}
              onChange={(e) => setOrigin(e.target.value)}
              className="min-w-0 flex-1 bg-transparent py-3 text-base outline-none"
            />
          </div>
          <button type="submit" disabled={busy || !origin} className={BUTTON}>
            {busy ? <Spinner /> : null}
            {t("siteSubmit")}
          </button>
        </form>
        {error && <ErrorNote text={error} />}
        <details className="group rounded-2xl bg-surface px-4 py-3 text-sm">
          <summary className="cursor-pointer list-none font-medium marker:hidden">
            <span className="inline-flex items-center gap-2">
              <ShieldIcon />
              {t("whyTitle")}
            </span>
          </summary>
          <p className="mt-2 leading-relaxed text-muted">{t("whyBody")}</p>
        </details>
      </section>
    );
  }

  const platform = detectPlatform(started.origin);
  const methods = methodsFor(started);
  const shownError =
    state === "idle" && result && result.status === "pending"
      ? methodError(method, result.errors, result.error)
      : null;
  const autoStopped = nextCheckDelayS(attempt) === null && state === "idle";
  const seen = shownError ? foundValue(method, result?.found) : null;
  const expected = method === "dns" ? (started.dns_record?.value ?? "") : started.http_file.content;

  return (
    <section className="flex flex-col gap-5 rounded-3xl border border-line bg-background p-5 sm:p-7">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-brand">
            <GlobeIcon />
          </span>
          <div className="min-w-0">
            <p className="truncate font-semibold">{hostOf(started.origin)}</p>
            <p className="text-xs text-muted">{t(`platform.${platform}`)}</p>
          </div>
        </div>
        {state !== "verified" && (
          <button type="button" onClick={reset} className="text-sm font-medium text-brand">
            {t("changeSite")}
          </button>
        )}
      </div>

      {state === "verified" ? (
        <Verified
          title={t("verifiedTitle")}
          body={t("verifiedBody", {
            method: t(`verifiedBy.${result?.method ?? "dns_txt"}`),
          })}
          action={t("continue")}
          onContinue={() => verifiedRef.current(started)}
        />
      ) : (
        <>
          <div className="flex flex-col gap-1.5">
            <h2 className="text-xl font-semibold tracking-tight">{t("chooseTitle")}</h2>
            <p className="text-sm text-muted">{t("chooseHelp")}</p>
          </div>
          <div
            role="radiogroup"
            aria-label={t("chooseTitle")}
            className="grid gap-3 sm:grid-cols-2"
          >
            {methods.map((m, i) => (
              <MethodCard
                key={m}
                selected={method === m}
                onSelect={() => setMethod(m)}
                icon={<MethodIcon method={m} />}
                title={t(`methods.${m}.title`)}
                time={t(`methods.${m}.time`)}
                description={t(`methods.${m}.description`)}
                badge={i === 0 ? t("recommended") : null}
              />
            ))}
          </div>
          {!started.dns_available && <p className="text-xs text-muted">{t("noDns")}</p>}
          <p className="text-xs text-muted">{t("remembered")}</p>
          <Instructions method={method} started={started} platform={platform} />
          <StatusBar
            state={state}
            busy={state === "checking"}
            waiting={t("statusWaiting")}
            checkingText={t("statusChecking")}
            stoppedText={
              autoStopped ? t("statusStopped") : t("statusEvery", { seconds: AUTO_CHECK.intervalS })
            }
            errorText={shownError ? (tErr.has(shownError) ? tErr(shownError) : shownError) : null}
            compare={
              seen
                ? { seen, expected, seenLabel: t("seenLabel"), expectedLabel: t("expectedLabel") }
                : null
            }
            action={t("checkNow")}
            onCheck={() => void check(false)}
          />
          {result?.status === "expired" && (
            <button type="button" onClick={reset} className={SECONDARY}>
              {t("restart")}
            </button>
          )}
          {error && <ErrorNote text={error} />}
        </>
      )}
    </section>
  );
}

function Instructions({
  method,
  started,
  platform,
}: {
  method: OwnershipMethod;
  started: VerifyStarted;
  platform: Platform;
}) {
  const t = useTranslations("Phase3.ownership");
  const steps: ReactNode[] = [];
  if (method === "ai") {
    const prompt = t("prompt", {
      path: FILE_SUGGESTION,
      token: started.http_file.content,
      meta: started.meta_tag.html,
      head: "<head>",
    });
    steps.push(
      <Step key="1" n={1} title={t("ai.step1")}>
        <CodeBox text={prompt} />
      </Step>,
      <Step key="2" n={2} title={t("ai.step2")}>
        <p className="text-sm text-muted">
          {t(platform === "custom" ? "ai.step2Help" : "ai.step2HelpPlatform", {
            platform: t(`platformName.${platform}`),
          })}
        </p>
      </Step>,
      <Step key="3" n={3} title={t("ai.step3")} />,
    );
  } else if (method === "file") {
    steps.push(
      <Step key="1" n={1} title={t("file.step1")}>
        <Field label={t("file.path")} value={FILE_SUGGESTION} />
        <p className="text-xs text-muted">{t("file.pathHelp")}</p>
      </Step>,
      <Step key="2" n={2} title={t("file.step2")}>
        <Field label={t("file.content")} value={started.http_file.content} />
      </Step>,
      <Step key="3" n={3} title={t("file.step3")}>
        <Field label={t("file.url")} value={started.http_file.url} />
      </Step>,
    );
  } else if (method === "meta") {
    steps.push(
      <Step key="1" n={1} title={t("meta.step1", { head: "<head>" })}>
        <Field label={t("meta.tag")} value={started.meta_tag.html} />
      </Step>,
      <Step key="2" n={2} title={t("meta.step2")}>
        <p className="text-sm text-muted">{t("meta.step2Help")}</p>
      </Step>,
    );
  } else if (started.dns_record) {
    steps.push(
      <Step key="1" n={1} title={t("dns.step1")}>
        <Field label={t("dns.host")} value={started.dns_record.host} />
        <Field label={t("dns.type")} value={started.dns_record.type} />
        <Field label={t("dns.value")} value={started.dns_record.value} />
      </Step>,
      <Step key="2" n={2} title={t("dns.step2")}>
        <p className="text-sm text-muted">{t("dns.step2Help")}</p>
      </Step>,
    );
  }
  return <ol className="flex flex-col gap-4 rounded-2xl border border-line p-5">{steps}</ol>;
}

function Step({ n, title, children }: { n: number; title: string; children?: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-surface-strong text-sm font-semibold">
        {n}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2 pt-0.5">
        <p className="font-medium">{title}</p>
        {children}
      </div>
    </li>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  const t = useTranslations("Phase3.setup");
  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs font-medium text-muted">{label}</span>
      <div className="flex items-center gap-2">
        <code className="min-w-0 flex-1 rounded-lg bg-surface px-3 py-2 font-mono text-xs break-all">
          {value}
        </code>
        <CopyButton text={value} label={t("copy")} copiedLabel={t("copied")} variant="outline" />
      </div>
    </div>
  );
}

function CodeBox({ text }: { text: string }) {
  const t = useTranslations("Phase3.setup");
  return (
    <div className="flex flex-col gap-2 rounded-xl bg-surface p-3">
      <pre className="max-h-56 overflow-auto font-mono text-xs leading-relaxed whitespace-pre-wrap">
        {text}
      </pre>
      <div className="self-end">
        <CopyButton text={text} label={t("copy")} copiedLabel={t("copied")} />
      </div>
    </div>
  );
}

function MethodCard({
  selected,
  onSelect,
  icon,
  title,
  time,
  description,
  badge,
}: {
  selected: boolean;
  onSelect: () => void;
  icon: ReactNode;
  title: string;
  time: string;
  description: string;
  badge: string | null;
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onSelect}
      className={`flex items-start gap-3 rounded-2xl border p-4 text-left transition ${
        selected
          ? "border-brand bg-brand-soft ring-1 ring-brand"
          : "border-line hover:border-brand/60 hover:bg-surface"
      }`}
    >
      <span
        className={`flex size-9 shrink-0 items-center justify-center rounded-xl ${
          selected ? "bg-brand text-brand-contrast" : "bg-surface-strong"
        }`}
      >
        {icon}
      </span>
      <span className="flex min-w-0 flex-col gap-1">
        <span className="flex flex-wrap items-center gap-2">
          <span className="font-semibold">{title}</span>
          {badge && (
            <span className="rounded-full bg-brand px-2 py-0.5 text-[11px] font-semibold text-brand-contrast">
              {badge}
            </span>
          )}
        </span>
        <span className="text-xs font-medium text-muted">{time}</span>
        <span className="text-sm text-muted">{description}</span>
      </span>
    </button>
  );
}

function StatusBar({
  state,
  busy,
  waiting,
  checkingText,
  stoppedText,
  errorText,
  compare,
  action,
  onCheck,
}: {
  compare: { seen: string; expected: string; seenLabel: string; expectedLabel: string } | null;
  state: CheckState;
  busy: boolean;
  waiting: string;
  checkingText: string;
  stoppedText: string | null;
  errorText: string | null;
  action: string;
  onCheck: () => void;
}) {
  return (
    <div
      aria-live="polite"
      className="flex flex-col gap-3 rounded-2xl bg-surface p-4 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-3 text-sm">
        <span className="mt-0.5 text-brand">{busy ? <Spinner /> : <PulseDot />}</span>
        <div className="flex flex-col gap-1">
          <span className="font-medium">{state === "checking" ? checkingText : waiting}</span>
          {stoppedText && <span className="text-muted">{stoppedText}</span>}
          {errorText && <span className="text-sev-high">{errorText}</span>}
          {compare && (
            <dl className="mt-1 grid gap-1 text-xs">
              <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-2">
                <dt className="shrink-0 font-medium text-muted sm:w-28">{compare.seenLabel}</dt>
                <dd className="font-mono break-all text-sev-high">{compare.seen}</dd>
              </div>
              <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-2">
                <dt className="shrink-0 font-medium text-muted sm:w-28">{compare.expectedLabel}</dt>
                <dd className="font-mono break-all text-score-good">{compare.expected}</dd>
              </div>
            </dl>
          )}
        </div>
      </div>
      <button type="button" onClick={onCheck} disabled={busy} className={SECONDARY}>
        {action}
      </button>
    </div>
  );
}

function Verified({
  title,
  body,
  action,
  onContinue,
}: {
  title: string;
  body: string;
  action: string;
  onContinue: () => void;
}) {
  return (
    <div className="flex flex-col items-start gap-4 rounded-2xl border border-score-good/40 bg-surface p-5">
      <span className="flex size-11 items-center justify-center rounded-full bg-score-good text-white">
        <CheckIcon />
      </span>
      <div className="flex flex-col gap-1">
        <p className="text-lg font-semibold">{title}</p>
        <p className="text-sm text-muted">{body}</p>
      </div>
      <button type="button" onClick={onContinue} className={BUTTON}>
        {action}
      </button>
    </div>
  );
}

function ErrorNote({ text }: { text: string }) {
  return (
    <p role="alert" className="rounded-xl bg-sev-high-soft px-4 py-3 text-sm text-sev-high">
      {text}
    </p>
  );
}

// --- simgeler (satır içi SVG, bağımlılık yok)

function Svg({ children }: { children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

function GlobeIcon() {
  return (
    <Svg>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18" />
    </Svg>
  );
}

function ShieldIcon() {
  return (
    <Svg>
      <path d="M12 3l7 3v6c0 4.5-3 8-7 9-4-1-7-4.5-7-9V6l7-3z" />
      <path d="M9 12l2 2 4-4" />
    </Svg>
  );
}

function CheckIcon() {
  return (
    <Svg>
      <path d="M5 12.5l4.5 4.5L19 7.5" />
    </Svg>
  );
}

function MethodIcon({ method }: { method: OwnershipMethod }) {
  if (method === "ai") {
    return (
      <Svg>
        <path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8L12 3z" />
        <path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15z" />
      </Svg>
    );
  }
  if (method === "file") {
    return (
      <Svg>
        <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z" />
        <path d="M14 3v5h5M9 13h6M9 17h4" />
      </Svg>
    );
  }
  if (method === "meta") {
    return (
      <Svg>
        <path d="M8 8l-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14" />
      </Svg>
    );
  }
  return (
    <Svg>
      <rect x="3" y="4" width="18" height="6" rx="1.5" />
      <rect x="3" y="14" width="18" height="6" rx="1.5" />
      <path d="M7 7h.01M7 17h.01" />
    </Svg>
  );
}

function Spinner() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="16"
      height="16"
      className="animate-spin motion-reduce:animate-none"
      aria-hidden="true"
    >
      <circle
        cx="12"
        cy="12"
        r="9"
        fill="none"
        stroke="currentColor"
        strokeOpacity="0.25"
        strokeWidth="3"
      />
      <path
        d="M21 12a9 9 0 0 0-9-9"
        fill="none"
        stroke="currentColor"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </svg>
  );
}

function PulseDot() {
  return (
    <span className="relative flex size-3">
      <span className="absolute inline-flex size-full animate-ping rounded-full bg-brand opacity-50 motion-reduce:animate-none" />
      <span className="relative inline-flex size-3 rounded-full bg-brand" />
    </span>
  );
}
