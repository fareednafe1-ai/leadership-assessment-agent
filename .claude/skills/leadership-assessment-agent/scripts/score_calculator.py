#!/usr/bin/env python3
"""Compute composite competency scores, fit %, confidence and recommendation (1-5 scale).

Usage:
  score_calculator.py scores.json [--json]
  score_calculator.py --compare a.json b.json [c.json ...]

Input schema: see assets/scores_template.json
"""
import argparse
import json
import sys

SOURCES = ("interview", "psychometrics", "cv")
WEIGHTS_BY_INSTRUMENT = {
    "hogan": {"interview": 0.60, "psychometrics": 0.25, "cv": 0.15},
    # CliftonStrengths is not validated for selection (Gallup) -> never scored.
    "clifton": {"interview": 0.75, "psychometrics": 0.0, "cv": 0.25},
    "none": {"interview": 0.75, "psychometrics": 0.0, "cv": 0.25},
}
DEFAULT_RULES = {
    "recommend_min": 3.80,
    "conditional_min": 2.60,
    "critical_ok": 3.0,
    "critical_floor": 2.0,
}
LABELS = {
    "recommend": "يُوصى به",
    "conditional": "يُوصى به بتحفظ",
    "not_recommended": "لا يُوصى به",
}
VERDICTS = {"suitable": "ملائم", "unsuitable": "غير ملائم"}
CONF_RANK = {"low": 0, "medium": 1, "high": 2}
CONF_AR = {"low": "منخفضة", "medium": "متوسطة", "high": "عالية"}
SOURCE_AR = {"interview": "المقابلة", "psychometrics": "المقياس", "cv": "السيرة"}


class InputError(Exception):
    pass


def level(score):
    if score >= 4.5:
        return "متميز"
    if score >= 3.5:
        return "قوي"
    if score >= 2.5:
        return "مقبول"
    if score >= 1.5:
        return "دون المطلوب"
    return "ضعيف"


def fit_band(pct):
    if pct >= 70:
        return "ملاءمة عالية"
    if pct >= 40:
        return "ملاءمة متوسطة مع مجالات تطوير"
    return "ملاءمة منخفضة"


def check_score(name, key, v):
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"'{name}': درجة {key} يجب أن تكون رقماً 1-5 أو null (القيمة: {v!r})")
    if not 1 <= v <= 5:
        raise InputError(f"'{name}': درجة {key}={v} خارج النطاق 1-5")
    return float(v)


def evaluate(data):
    instrument = (data.get("psychometric_used") or "none").lower()
    if instrument not in WEIGHTS_BY_INSTRUMENT:
        raise InputError(f"psychometric_used يجب أن يكون hogan أو clifton أو none (القيمة: {instrument!r})")
    sw = dict(WEIGHTS_BY_INSTRUMENT[instrument])
    if data.get("source_weights"):
        custom = data["source_weights"]
        unknown = set(custom) - set(SOURCES)
        if unknown:
            raise InputError(f"مفاتيح غير معروفة في source_weights: {sorted(unknown)}")
        sw.update(custom)
        if instrument != "hogan":
            sw["psychometrics"] = 0.0
        total = sum(sw.values())
        if abs(total - 1) > 0.01:
            raise InputError(f"مجموع source_weights = {total:.2f} ويجب أن يساوي 1")
    rules = {**DEFAULT_RULES, **data.get("rules", {})}

    comps = data.get("competencies") or []
    if not comps:
        raise InputError("لا توجد جدارات")

    group_weights = data.get("group_weights") or {}
    for g, gw in group_weights.items():
        if isinstance(gw, bool) or not isinstance(gw, (int, float)) or gw < 0:
            raise InputError(f"group_weights['{g}'] يجب أن يكون رقماً غير سالب")
    active_in_group = {}
    for c in comps:
        if not c.get("excluded") and c.get("group"):
            active_in_group[c["group"]] = active_in_group.get(c["group"], 0) + 1

    rows, excluded, blocked, warnings = [], [], [], []
    for c in comps:
        name = c.get("name", "?")
        group = c.get("group")
        w = c.get("weight")
        if w is None and not c.get("excluded"):
            if not group or group not in group_weights:
                raise InputError(f"'{name}': لا يوجد weight ولا group له وزن في group_weights")
            w = group_weights[group] / active_in_group[group]
        if not c.get("excluded") and (isinstance(w, bool) or not isinstance(w, (int, float)) or w <= 0):
            raise InputError(f"'{name}': الوزن يجب أن يكون رقماً موجباً")
        scores = c.get("scores", {})
        unknown = set(scores) - set(SOURCES)
        if unknown:
            raise InputError(f"'{name}': مفاتيح درجات غير معروفة {sorted(unknown)} (المسموح: {list(SOURCES)})")
        s = {k: check_score(name, k, scores.get(k)) for k in SOURCES}
        if instrument != "hogan" and s["psychometrics"] is not None:
            raise InputError(f"'{name}': لا تُحتسب درجة مقياس مع {instrument} — اجعل psychometrics = null")
        if c.get("excluded"):
            excluded.append(name)
            continue
        if s["interview"] is None:
            blocked.append(name)
            continue
        avail = {k: v for k, v in s.items() if v is not None and sw[k] > 0}
        wsum = sum(sw[k] for k in avail)
        eff = {k: sw[k] / wsum for k in avail}
        composite = sum(avail[k] * eff[k] for k in avail)
        conf = (c.get("confidence") or "medium").lower()
        if conf not in CONF_RANK:
            raise InputError(f"'{name}': confidence يجب أن يكون high أو medium أو low")
        rows.append({
            "name": name,
            "group": group,
            "domain": c.get("domain"),
            "weight": round(w, 3),
            "critical": bool(c.get("critical")),
            "scores": s,
            "effective_source_weights": {k: round(v, 3) for k, v in eff.items()},
            "composite_raw": composite,
            "composite": round(composite, 2),
            "level": level(composite),
            "confidence": conf,
            "conflict_flag": bool(c.get("conflict_flag")),
        })

    if blocked:
        raise InputError(
            "لا توجد درجة مقابلة للجدارات التالية: " + "، ".join(blocked)
            + ". المطلوب قرار المستشار: إعادة السؤال، أو استبعاد الجدارة (excluded: true)، "
              "أو إدخال درجة مقابلة مع confidence: low.")
    if not rows:
        raise InputError("كل الجدارات مستبعدة")

    wsum = sum(r["weight"] for r in rows)
    overall = sum(r["composite_raw"] * r["weight"] for r in rows) / wsum

    def summarize(key):
        out = {}
        for r_ in rows:
            k = r_.get(key)
            if not k:
                continue
            acc = out.setdefault(k, [0.0, 0.0, 0])
            acc[0] += r_["composite_raw"] * r_["weight"]
            acc[1] += r_["weight"]
            acc[2] += 1
        return {k: {"score": round(v[0] / v[1], 2), "level": level(v[0] / v[1]), "items": v[2]} for k, v in out.items()}
    groups_summary = summarize("group")
    domains_summary = summarize("domain")
    fit = (overall - 1) / 4 * 100

    crit = [r for r in rows if r["critical"]]
    crit_below_ok = [r for r in crit if r["composite_raw"] < rules["critical_ok"]]
    crit_below_floor = [r for r in crit if r["composite_raw"] < rules["critical_floor"]]
    hds = data.get("hds_risks_confirmed") or []
    if hds and instrument != "hogan":
        raise InputError("hds_risks_confirmed لا يُستخدم إلا مع هوجان")
    hds_unmanageable = [h for h in hds if not h.get("manageable", False)]
    hds_manageable = [h for h in hds if h.get("manageable", False)]

    reasons = []
    if overall < rules["conditional_min"]:
        rec = "not_recommended"
        reasons.append(f"الدرجة الإجمالية {overall:.2f} أقل من {rules['conditional_min']:.2f}")
    elif crit_below_floor:
        rec = "not_recommended"
        reasons.append("جدارة حرجة أقل من الحد الأدنى: " + "، ".join(r["name"] for r in crit_below_floor))
    elif len(crit_below_ok) > 1:
        rec = "not_recommended"
        reasons.append("أكثر من جدارة حرجة دون المستوى: " + "، ".join(r["name"] for r in crit_below_ok))
    elif hds_unmanageable:
        rec = "not_recommended"
        reasons.append("خطر سلوكي تحت الضغط مؤكد بدليل وغير قابل للإدارة: "
                       + "، ".join(h["scale"] for h in hds_unmanageable))
    elif overall >= rules["recommend_min"] and not crit_below_ok and not hds_manageable:
        rec = "recommend"
        reasons.append(f"الدرجة الإجمالية {overall:.2f} ≥ {rules['recommend_min']:.2f} وجميع الجدارات الحرجة في المستوى المطلوب")
    else:
        rec = "conditional"
        if overall < rules["recommend_min"]:
            reasons.append(f"الدرجة الإجمالية {overall:.2f} بين {rules['conditional_min']:.2f} و{rules['recommend_min']:.2f}")
        if crit_below_ok:
            reasons.append("جدارة حرجة تحتاج تطويراً: " + crit_below_ok[0]["name"])
        if hds_manageable:
            reasons.append("خطر سلوكي مؤكد قابل للإدارة بخطة تطوير: " + "، ".join(h["scale"] for h in hds_manageable))

    # confidence: lowest among critical competencies (or all if none critical)
    pool = crit or rows
    overall_conf = min((r["confidence"] for r in pool), key=CONF_RANK.get)
    if any(r["confidence"] == "low" for r in rows) and overall_conf == "high":
        overall_conf = "medium"

    conflicts = [r["name"] for r in rows if r["conflict_flag"]]
    status = "نهائية" if not conflicts else "مسودة — توجد تعارضات غير محسومة"
    if conflicts:
        warnings.append("تعارض بين الدرجة والدليل لم يُحسم في: " + "، ".join(conflicts))
    if excluded:
        warnings.append("جدارات مستبعدة بقرار المستشار (أعيد توزيع وزنها): " + "، ".join(excluded))

    if data.get("consultant_override") is not None:
        raise InputError("consultant_override أُلغي — استخدم consultant_verdict (انظر 08-scoring.md)")
    verdict = data.get("consultant_verdict")
    final_verdict, alignment = None, None
    if verdict:
        v = verdict.get("verdict")
        if v not in VERDICTS:
            raise InputError("consultant_verdict.verdict يجب أن يكون suitable (ملائم) أو unsuitable (غير ملائم)")
        conflict = (v == "unsuitable" and rec == "recommend") or (v == "suitable" and rec == "not_recommended")
        if conflict:
            for f in ("reason", "by", "date"):
                if not str(verdict.get(f) or "").strip():
                    raise InputError(f"الحكم ({VERDICTS[v]}) يخالف المؤشر الآلي ({LABELS[rec]}) — "
                                     f"يتطلب consultant_verdict الحقل '{f}' لتوثيق سبب الحكم")
            alignment = "مخالف للمؤشر الآلي — السبب موثّق"
        else:
            alignment = "متسق مع المؤشر الآلي"
        final_verdict = VERDICTS[v]

    for r in rows:
        r.pop("composite_raw")
    return {
        "candidate": data.get("candidate", ""),
        "position": data.get("position", ""),
        "psychometric_used": instrument,
        "source_weights": sw,
        "competencies": rows,
        "excluded": excluded,
        "groups": groups_summary,
        "domains": domains_summary,
        "overall_score": round(overall, 2),
        "fit_pct": int(round(fit)),
        "fit_band": fit_band(fit),
        "overall_confidence": overall_conf,
        "auto_recommendation": LABELS[rec],
        "reasons": reasons,
        "final_verdict": final_verdict or "بانتظار حكم المستشار",
        "verdict_alignment": alignment,
        "verdict": verdict,
        "status": status,
        "warnings": warnings,
    }


def print_report(r):
    pct = lambda v: f"{round(v * 100)}%"
    print(f"المرشح: {r['candidate']}  |  المنصب: {r['position']}  |  المقياس: {r['psychometric_used']}")
    print("أوزان المصادر: " + "، ".join(f"{SOURCE_AR[k]} {pct(v)}" for k, v in r["source_weights"].items() if v > 0))
    print("-" * 92)
    print(f"{'الجدارة':<40}{'الوزن':>6}{'سيرة':>6}{'مقياس':>7}{'مقابلة':>8}{'مركّبة':>8}  التقدير  الثقة")
    for c in r["competencies"]:
        s = c["scores"]
        g = lambda k: "-" if s.get(k) is None else f"{s[k]:g}"
        star = "★ " if c["critical"] else "  "
        flag = " ⚠" if c["conflict_flag"] else ""
        print(f"{star}{c['name']:<38}{c['weight']:>6.1f}{g('cv'):>6}{g('psychometrics'):>7}{g('interview'):>8}"
              f"{c['composite']:>8.2f}  {c['level']:<11} {CONF_AR[c['confidence']]}{flag}")
    print("-" * 92)
    if r["groups"]:
        print("ملخص المجموعات: " + " | ".join(f"{k}: {v['score']:.2f} ({v['level']})" for k, v in r["groups"].items()))
    if r["domains"]:
        print("ملف المجالات:   " + " | ".join(f"{k}: {v['score']:.2f}" for k, v in r["domains"].items()))
    print(f"الدرجة الإجمالية: {r['overall_score']:.2f} / 5")
    print(f"نسبة الملاءمة: {r['fit_pct']}% — {r['fit_band']}  |  مستوى الثقة الإجمالي: {CONF_AR[r['overall_confidence']]}")
    print(f"المؤشر الآلي: {r['auto_recommendation']}")
    for x in r["reasons"]:
        print(f"  • {x}")
    if r["verdict"]:
        v = r["verdict"]
        line = f"حكم المستشار: {r['final_verdict']} ({r['verdict_alignment']})"
        if v.get("reason"):
            line += f" — {v['reason']}"
        if v.get("by"):
            line += f" [{v['by']}، {v.get('date', '')}]"
        print(line)
    else:
        print("حكم المستشار: بانتظار حكم المستشار")
    print(f"حالة النتيجة: {r['status']}")
    for w in r["warnings"]:
        print(f"⚠ {w}")


def compare(paths):
    results = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            results.append(evaluate(json.load(f)))
    names = [c["name"] for c in results[0]["competencies"]]
    for r in results[1:]:
        if [c["name"] for c in r["competencies"]] != names:
            print("⚠ تختلف الجدارات بين المرشحين — المقارنة غير صالحة. استخدم المصفوفة نفسها للجميع.", file=sys.stderr)
            break
    head = f"{'الجدارة':<40}" + "".join(f"{r['candidate'][:14]:>16}" for r in results)
    print(head)
    print("-" * len(head))
    for i, n in enumerate(names):
        cells = ""
        for r in results:
            c = r["competencies"][i] if i < len(r["competencies"]) else None
            cells += f"{(c['composite'] if c else '-'):>16}"
        print(f"{n:<40}{cells}")
    print("-" * len(head))
    gnames = list(results[0]["groups"].keys())
    for g in gnames:
        print(f"{g:<40}" + "".join(f"{r['groups'].get(g, {}).get('score', '-'):>16}" for r in results))
    for label, key in (("الدرجة الإجمالية", "overall_score"), ("نسبة الملاءمة %", "fit_pct"),
                       ("الثقة", "overall_confidence"), ("المؤشر الآلي", "auto_recommendation"), ("الحكم", "final_verdict")):
        vals = [CONF_AR.get(r[key], r[key]) if key == "overall_confidence" else r[key] for r in results]
        print(f"{label:<40}" + "".join(f"{str(v):>16}" for v in vals))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--compare", action="store_true")
    a = ap.parse_args()
    try:
        if a.compare:
            compare(a.files)
            return
        with open(a.files[0], encoding="utf-8") as f:
            result = evaluate(json.load(f))
    except InputError as e:
        sys.exit(f"خطأ في المدخلات: {e}")
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result)


if __name__ == "__main__":
    main()
