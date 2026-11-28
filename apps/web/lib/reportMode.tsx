"use client";

import { createContext, useContext, type ReactNode } from "react";
import { assetUrl } from "./api";

/** Rapor bileşenlerinin çalışma kipi. Örnek rapor (PRE_PHASE3 A2) sabit veriyle gösterilir:
 * tarama başlatan/yeniden tarayan düğmeler gizlenir, ekran görüntüleri API yerine statik
 * dosyalardan (`/sample-report/<asset>`) gelir. */
type ReportMode = { sample: boolean; assetBase: string | null };

const ReportModeContext = createContext<ReportMode>({ sample: false, assetBase: null });

export function SampleReportProvider({
  assetBase,
  children,
}: {
  assetBase: string;
  children: ReactNode;
}) {
  return (
    <ReportModeContext.Provider value={{ sample: true, assetBase }}>
      {children}
    </ReportModeContext.Provider>
  );
}

export function useIsSampleReport(): boolean {
  return useContext(ReportModeContext).sample;
}

export function useAssetUrl(): (scanId: string, assetId: string) => string {
  const { assetBase } = useContext(ReportModeContext);
  return assetBase
    ? (_scanId, assetId) => `${assetBase}/${encodeURIComponent(assetId)}.webp`
    : assetUrl;
}
