import { describe, expect, it } from "vitest";
import {
  type ActiveResult,
  groupResults,
  headline,
  isFinished,
  levelBResults,
  scopeList,
} from "@/lib/phase3";

function result(status: ActiveResult["status"], title = "t"): ActiveResult {
  return {
    pack: "generic",
    status,
    title,
    status_text: status,
    reason_text: null,
    untested_texts: [],
  };
}

describe("Faz 3 raporu", () => {
  it("bakılmayanları güvenliden ayırır (dört durum ayrı grupta)", () => {
    const groups = groupResults({
      "active.generic.b": result("safe"),
      "active.generic.a": result("vulnerable"),
      "active.supabase.x": result("skipped"),
      "active.firebase.y": result("not_applicable"),
      "active.generic.z": result("error"),
    });
    expect(groups.safe.map(([id]) => id)).toEqual(["active.generic.b"]);
    expect(groups.skipped.map(([id]) => id)).toEqual(["active.supabase.x"]);
    expect(groups.not_applicable.map(([id]) => id)).toEqual(["active.firebase.y"]);
    expect(groups.error.map(([id]) => id)).toEqual(["active.generic.z"]);
    expect(groups.vulnerable).toHaveLength(1);
  });

  it("başlık sayıdır ve sıfır olan önem düzeylerini göstermez", () => {
    const top = headline({
      summary: { findings: 3, by_severity: { critical: 2, high: 1, medium: 0 } },
      findings: [],
    });
    expect(top).toEqual({
      count: 3,
      bySeverity: [
        ["critical", 2],
        ["high", 1],
      ],
    });
  });

  it("kapsam yol önekli girdileri de listeler", () => {
    expect(
      scopeList({
        origins: ["https://siten.com"],
        paths: [["https://firestore.googleapis.com", "/v1/projects/demo/"]],
      }),
    ).toEqual(["https://siten.com", "https://firestore.googleapis.com/v1/projects/demo/"]);
    expect(scopeList(null)).toEqual([]);
  });

  it("bitmiş durumları tanır", () => {
    expect(isFinished("done") && isFinished("failed")).toBe(true);
    expect(isFinished("running") || isFinished("queued")).toBe(false);
  });
});

describe("levelBResults", () => {
  it("yalnızca B testlerini, önce açıkları sıralar", () => {
    const r = (status: string, level?: "B") =>
      ({
        pack: "authz",
        status,
        title: status,
        status_text: status,
        reason_text: null,
        untested_texts: [],
        level,
      }) as never;
    const out = levelBResults({
      results: {
        "active.generic.x": r("vulnerable"),
        "active.authz.s": r("skipped", "B"),
        "active.authz.v": r("vulnerable", "B"),
      },
    });
    expect(out.map(([id]) => id)).toEqual(["active.authz.v", "active.authz.s"]);
  });
});
