#!/usr/bin/env python3
"""전세문턱(JEONSE THRESHOLD) 자동 검수 — 정적 문구·법적 고지·규정 경계값 독립 검산·화면 조작·폭 넘침·인쇄.

사용:
  python3 work/venture/jeonse/check_jeonse.py            # 로컬 (index.html + 로컬 서버)
  python3 work/venture/jeonse/check_jeonse.py --live     # https://jeonse.pickteller.com/
  python3 work/venture/jeonse/check_jeonse.py --live https://hjj33776-lgtm.github.io/jeonse-threshold/
"""
from __future__ import annotations

import datetime
import functools
import http.server
import math
import os
import pathlib
import re
import socketserver
import sys
import threading
import time
import urllib.request

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/.pw-browsers")
os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.libs/root/usr/lib/x86_64-linux-gnu")
os.environ.setdefault("TMPDIR", "/workspace/tmp/pw")
os.environ.setdefault("FONTCONFIG_FILE", "/workspace/work/ventur/fonts.conf")
os.environ["FONTCONFIG_FILE"] = "/workspace/work/venture/fonts.conf"
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent
PORT = 8969
LIVE = "https://jeonse.pickteller.com/"

# ── 독립 참조 모델 (규정 수치를 이 스크립트에서 따로 계산) ──────────────
RATIO = {
    2026: {"none": {"metro": 80, "other": 90}, "one": {"metro": 80, "other": 90}},
    2027: {"none": {"metro": 80, "other": 90}, "one": {"metro": 70, "other": 80}},
}


def ratio(year, houses, region):
    if houses == "many":
        return None
    return RATIO[year][houses][region]


def hf_ref(st):
    """HF 일반전세자금보증 한도 3가지 → 8/9 → 대출 가능액 (만원)."""
    used = max(0, st.get("used", 0))
    deposit = max(0, st.get("deposit", 0))
    assessed = max(0, st.get("assessed", 0))
    debt = max(0, st.get("debt", 0))
    houses = st.get("houses", "one")
    if houses == "none":
        i1 = max(0, 40000 - used)
    elif houses == "one":
        i1 = 18000 if st.get("hregion") == "metro" else 20000
    else:
        i1 = 0
    i2 = max(0, deposit * 80 // 100 - used)
    i3 = max(0, assessed - debt)
    raw = min(i1, i2, i3)
    adjusted = raw * 8 // 9 if st.get("region") == "metro" else raw
    r = ratio(2027, houses, st.get("region", "metro"))
    loan_by = adjusted * 100 // r if r else 0
    cap = 20000 if (houses == "one" and st.get("region") == "metro") else None
    loan = min(loan_by, cap) if cap is not None else loan_by
    return {"item1": i1, "item2": i2, "item3": i3, "rawMin": raw, "adjusted": adjusted, "loanByRatio": loan_by, "loan": loan}


def dsr_ref(y2, y1, y0):
    """DSR 소득산정 예고안: 20% 초과 2년 평균, 30% 초과 2·3년 평균 중 작은 값."""
    if y1 <= 0:
        return {"mode": "one", "recog": y0, "growth": None}
    if y0 <= y1 or (y0 - y1) * 100 <= 20 * y1:
        return {"mode": "one", "recog": y0, "growth": (y0 - y1) / y1 * 100}
    if (y0 - y1) * 100 <= 30 * y1:
        return {"mode": "two", "recog": (y0 + y1) / 2, "growth": (y0 - y1) / y1 * 100}
    avg2 = (y0 + y1) / 2
    avg3 = (y0 + y1 + y2) / 3 if y2 > 0 else avg2
    return {"mode": "three", "recog": min(avg2, avg3), "growth": (y0 - y1) / y1 * 100}


def add_months(u: datetime.date, n: int) -> datetime.date:
    y = u.year
    m = u.month - 1 + n
    y += m // 12
    m = m % 12 + 1
    # 해당 월 마지막 날
    if m == 12:
        last = 31
    else:
        last = (datetime.date(y, m + 1, 1) - datetime.timedelta(days=1)).day
    return datetime.date(y, m, min(u.day, last))


def implicit_ref(iso: str):
    d = datetime.date.fromisoformat(iso)
    start = d + datetime.timedelta(days=1)
    deemed = add_months(start, -2)
    ok = deemed <= datetime.date(2026, 12, 31)
    if datetime.date(2026, 8, 13) <= d <= datetime.date(2026, 12, 31):
        bucket = "old"
    elif datetime.date(2026, 12, 31) < d <= datetime.date(2027, 2, 27):
        bucket = "gap"
    elif d > datetime.date(2027, 2, 27):
        bucket = "new"
    else:
        bucket = "before"
    return {"start": start.isoformat(), "deemed": deemed.isoformat(), "ok": ok, "bucket": bucket}


class Report:
    def __init__(self):
        self.passed = 0
        self.failed = []

    def check(self, cond: bool, name: str, detail: str = ""):
        if cond:
            self.passed += 1
        else:
            self.failed.append(f"{name}" + (f" — {detail}" if detail else ""))


# ── 정적 검사 ────────────────────────────────────────────────────────────
REQUIRED_PHRASES = [
    "2027-01-01", "2026-12-31", "70%", "80%", "90%", "비거주 1주택자", "예외 5", "1.8억", "2억", "8/9", "4억",
    "DSR", "금감원 2026-12-11 시행세칙 개정 예고안", "2027-01-25", "2027-02-27", "2027-02-28", "묵시적 갱신",
    "여신심사위원회", "임대차계약", "보증금 미반환", "퇴거", "실거주", "직계존비속", "규제지역",
    "20%", "30%", "2년", "3년", "40%", "50%", "원금", "이자", "은행연합회", "HF", "HUG", "SGI",
    "보증비율", "한도 계수", "2억 4,000만", "1억 9,200만", "1억 6,800만", "2억 2,500만",
    "금융 자문", "승인 보장", "2027-01-24", "2026-08-13", "상담만",
    "2027 경제정책방향", "2026-12-22", "청년 버팀목", "39세", "보증부 월세대출", "1억원 이하", "전세임대",
]


def static_checks(html: str, rep: Report):
    for p in REQUIRED_PHRASES:
        rep.check(p in html, f"정적: 문구 '{p}'")
    hero = html.split("<!-- ── 딸깍이")[0]
    rep.check("금융 자문 아님" in hero, "정적: 히어로에 금융 자문 아님 고지")
    rep.check("DSR 소득산정 = 금감원 2026-12-11 시행세칙 개정 예고안" in hero, "정적: 히어로에 DSR 예고안 라벨")
    rep.check("2027-01-01 시행 · 1주택 70% / 80%" in hero, "정적: 히어로에 시행일·비율 고지")
    verdict = html.split('class="verdict"')[1].split("</div>")[0] if 'class="verdict"' in html else ""
    rep.check("금융 자문이 아니에요" in html.split('id="verdict"')[1].split("</aside>")[0], "정적: 결과 영역에 금융 자문 아님 고지")
    rep.check("금감원 2026-12-11 시행세칙 개정 예고안" in html.split('id="verdict"')[1].split("</aside>")[0], "정적: 결과 영역에 DSR 예고안 라벨")
    rep.check("금감원 2026-12-11 시행세칙 개정 예고안" in html.split('class="print-only print-head"')[1].split("</div>")[0], "정적: 인쇄 머리말에 DSR 예고안 라벨")
    rep.check("금융 자문 아님" in html.split('class="print-only print-head"')[1].split("</div>")[0], "정적: 인쇄 머리말에 금융 자문 아님 고지")
    rep.check("확정 전 예고안" in html or "예고안" in html.split('class="dsr-badge"')[1].split("</div>")[0], "정적: 카드 ④에 예고안 배지")
    for bad in ["보장합니다", "무조건 승인", "100% 확정", "반드시 대출", "정부 공식"]:
        rep.check(bad not in html, f"정적: 금지 표현 '{bad}' 없음")
    rep.check(not re.search(r"fetch\s*\(|XMLHttpRequest|sendBeacon|document\.cookie", html), "정적: 네트워크 전송·쿠키 코드 없음")
    rep.check(html.count("localStorage") <= 6, "정적: localStorage는 체크리스트에만 사용", str(html.count("localStorage")))
    hosts = set(re.findall(r"https?://([a-zA-Z0-9._-]+)", html))
    allowed = {
        "cdn.jsdelivr.net", "jeonse.pickteller.com", "pickteller.com", "schema.org", "www.w3.org",
        "fsc.go.kr", "www.fsc.go.kr", "www.fss.or.kr", "www.hf.go.kr", "www.khug.or.kr",
        "www.hankyung.com", "www.jejutwn.com", "www.fnnews.com", "m.inews24.com", "easymoney.kr",
        "aitrendnote.com", "estarfd.com", "www.edaily.co.kr", "contents.kakaopay.com", "sem2em.com",
        "loan.knowmoney.kr", "calculator.it.kr", "sungprofile.cloud", "www.hyundailoan.co.kr",
        "bbbora.com", "minsoftapp.com", "loan.itsjeong.com", "www.kmib.co.kr",
        "tax.pickteller.com", "forms.pickteller.com", "quote.pickteller.com", "payout.pickteller.com",
        "seller.pickteller.com", "homeshop.pickteller.com", "care.pickteller.com", "stay.pickteller.com",
        "pension.pickteller.com", "chairstack.pickteller.com", "benefit.pickteller.com", "saju.pickteller.com",
        "vitals.pickteller.com", "imo.pickteller.com", "exit.pickteller.com", "lighthouse.pickteller.com",
        "customs.pickteller.com", "rental.pickteller.com", "alba.pickteller.com", "move.pickteller.com", "implant.pickteller.com", "www.korea.kr",
    }
    rep.check(hosts <= allowed, "정적: 링크 호스트가 허용 목록 안", str(sorted(hosts - allowed)))
    rep.check(html.count("pf-tool") >= 23, "정적: 패밀리 바 23칩(22개 도구 + 허브)")
    rep.check('is-here" aria-current="page" href="./" title="전세문턱' in html, "정적: 패밀리 바 현재 칩 = 전세문턱")
    rep.check("https://lighthouse.pickteller.com/" in html, "정적: 패밀리 바에 간병등대 링크")
    rep.check("https://customs.pickteller.com/" in html, "정적: 패밀리 바에 직구통관체크 링크")
    rep.check("https://exit.pickteller.com/" in html, "정적: 패밀리 바에 퇴사나침반 링크")
    # 인쇄물 고정 면책
    rep.check("금융 자문이 아닌 참고용" in html or "금융 자문 아님" in html, "정적: 면책 고지")
    rep.check('name="robots" content="index,follow"' in html, "정적: robots index,follow")
    rep.check('rel="canonical" href="https://jeonse.pickteller.com/"' in html, "정적: canonical")
    rep.check('id="support"' in html and "범위 밖이에요" in html, "정적: 2027 전월세 지원은 범위 밖 참고 섹션으로 분리")
    rep.check("일반 버팀목 전세대출" in html and "4억원" in html and "지방 <b>3억원</b>" in html, "정적: 버팀목 보증금 완화 수치")
    rep.check("현행 유지" in html and "가계부채 관리" in html, "정적: 대출금액 한도 현행 유지 명시")


# ── 엔진(JS) 대조 ─────────────────────────────────────────────────────────
ENGINE_JS = r"""
() => {
  const J = window.JeonseThreshold;
  if (!J) return {error: 'no api'};
  const out = {ratio: {}, limits: [], dsr: [], implicit: [], dday: {}, allowed: {}};
  ['none','one','many'].forEach(h => ['metro','other'].forEach(r => [2026,2027].forEach(y => {
    out.ratio[y + '_' + h + '_' + r] = J.ratioFor(y, h, r);
  })));
  const sts = [
    {houses:'one', region:'metro', htype:'apt', hregion:'metro', rent:'other', live:'never'},
    {houses:'one', region:'metro', htype:'other', hregion:'metro', rent:'other', live:'never'},
    {houses:'one', region:'metro', htype:'apt', hregion:'other', rent:'other', live:'never'},
    {houses:'one', region:'metro', htype:'apt', hregion:'metro', rent:'family', live:'never'},
    {houses:'one', region:'metro', htype:'apt', hregion:'metro', rent:'vacant', live:'never'},
    {houses:'one', region:'metro', htype:'apt', hregion:'metro', rent:'other', live:'ever'},
    {houses:'none', region:'metro'},
    {houses:'many', region:'metro'}
  ];
  out.rest = sts.map(s => { const r = J.restriction(Object.assign({}, s)); return {level:r.level, target:r.target, reqs:r.reqs ? r.reqs.map(x=>x.ok) : null}; });
  ['none','legal','inherit','deposit','move','committee'].forEach(k => ['new','extend','implicit'].forEach(p => {
    out.allowed[k + '_' + p] = J.isAllowed(k, p);
    out.allowed[k + '_newTxt_' + p] = [J.exceptionOutcome(k).newTxt, J.exceptionOutcome(k).extTxt];
  }));
  const limCases = [
    {houses:'one', region:'metro', hregion:'metro', deposit:30000, used:0, assessed:22500, debt:0, loan:24000},
    {houses:'one', region:'metro', hregion:'other', deposit:30000, used:0, assessed:22500, debt:0, loan:24000},
    {houses:'none', region:'metro', deposit:30000, used:0, assessed:22500, debt:0, loan:24000},
    {houses:'none', region:'other', deposit:30000, used:0, assessed:22500, debt:0, loan:24000},
    {houses:'none', region:'metro', deposit:30000, used:5000, assessed:22500, debt:0, loan:24000},
    {houses:'none', region:'other', deposit:60000, used:0, assessed:40000, debt:0, loan:40000},
    {houses:'one', region:'metro', hregion:'metro', deposit:90000, used:0, assessed:22500, debt:0, loan:24000},
    {houses:'one', region:'metro', hregion:'other', deposit:30000, used:0, assessed:10000, debt:0, loan:24000},
    {houses:'one', region:'other', hregion:'metro', deposit:50000, used:0, assessed:50000, debt:10000, loan:24000},
    {houses:'many', region:'metro', deposit:30000, used:0, assessed:22500, debt:0, loan:24000}
  ];
  limCases.forEach(c => {
    const l = J.hfLimit(c);
    out.limits.push({item1:l.item1, item2:l.item2, item3:l.item3, rawMin:l.rawMin, minKey:l.minKey, adjusted:l.adjusted,
      loanByRatio:l.loanByRatio, loan:l.loan, capApplied:l.capApplied, overDeposit:l.overDeposit, eligible:l.eligible});
  });
  const dsrCases = [
    [5000,5000,6000],[5000,5000,6001],[5000,5000,6500],[5000,5000,6501],[5000,5000,6600],
    [4000,4500,6500],[8000,5000,7000],[6000,6000,8400],[5000,6000,5500],[5000,5000,5000],
    [3000,3000,5000],[3000,3000,4000],[0,5000,6000],[6000,6000,7800],[6000,6000,7801]
  ];
  dsrCases.forEach(c => { const d = J.dsrIncome(c[0], c[1], c[2]); out.dsr.push({y2:c[0], y1:c[1], y0:c[2], mode:d.mode, recog:d.recog, growth:d.growth, avg2:d.avg2, avg3:d.avg3}); });
  const mats = ['2026-08-12','2026-08-13','2026-12-31','2027-01-01','2027-01-31','2027-02-15','2027-02-27','2027-02-28','2027-03-01','2027-03-31','2027-04-30'];
  mats.forEach(m => { const r = J.implicitCalc(m); out.implicit.push({m, start:r.start, deemed:r.deemed, ok:r.ok, bucket:r.bucket}); });
  ['2026-12-20','2026-12-30','2026-12-31','2027-01-01','2026-12-01'].forEach(d => out.dday[d] = J.dday(d));
  const ds = J.dsrSummary(J.dsrIncome(5000,5000,6600), 24000, 4.5, 40);
  out.dsrSum = {interest: ds.interest, dsr: ds.dsr, maxInterest: ds.maxInterest, maxLoan: ds.maxLoan};
  const ds2 = J.dsrSummary(J.dsrIncome(5000,5000,6600), 30000, 6, 40);
  out.dsrSum2 = {interest: ds2.interest, dsr: ds2.dsr};
  return out;
}
"""


def engine_checks(eng: dict, rep: Report):
    if eng.get("error"):
        rep.check(False, "엔진: window.JeonseThreshold 접근", eng["error"])
        return
    for y in (2026, 2027):
        for h in ("none", "one", "many"):
            for r in ("metro", "other"):
                k = f"{y}_{h}_{r}"
                exp = ratio(y, h, r)
                rep.check(eng["ratio"].get(k) == exp, f"경계: ratioFor({y},{h},{r}) = {exp}", str(eng["ratio"].get(k)))
    exp_rest = [("target", True), ("no", False), ("no", False), ("no", False), ("no", False), ("no", False), ("none", False), ("multi", True)]
    for i, (lvl, tgt) in enumerate(exp_rest):
        got = eng["rest"][i]
        rep.check(got["level"] == lvl and got["target"] == tgt, f"경계: restriction #{i} → {lvl}/{tgt}", str(got))
    rep.check(eng["rest"][0]["reqs"] == [True, True, True], "경계: 제한 대상 3요건 모두 True")
    rep.check(eng["rest"][1]["reqs"] == [False, True, True], "경계: 아파트 외 → 요건①만 False")
    rep.check(eng["rest"][2]["reqs"] == [False, True, True], "경계: 보유 주택 그 외 지역 → 요건①만 False")
    rep.check(eng["rest"][3]["reqs"] == [True, False, True], "경계: 직계존비속 임대 → 요건②만 False")
    rep.check(eng["rest"][4]["reqs"] == [True, False, True], "경계: 공실·직접 거주 → 요건②만 False")
    rep.check(eng["rest"][5]["reqs"] == [True, True, False], "경계: 실거주 이력 있음 → 요건③만 False")

    # 예외 5 × 목적 (신규/연장/묵시적)
    exp_allowed = {
        "none": ("no", "no"), "legal": ("ok", "ok"), "inherit": ("no", "cond"),
        "deposit": ("no", "ok"), "move": ("no", "cond"), "committee": ("ok", "ok"),
    }
    for k, (a_new, a_ext) in exp_allowed.items():
        rep.check(eng["allowed"][f"{k}_new"] == a_new, f"예외: {k} 신규 = {a_new}", str(eng["allowed"][f"{k}_new"]))
        rep.check(eng["allowed"][f"{k}_extend"] == a_ext, f"예외: {k} 만기연장 = {a_ext}", str(eng["allowed"][f"{k}_extend"]))
        rep.check(eng["allowed"][f"{k}_implicit"] == a_ext, f"예외: {k} 묵시적 갱신 = {a_ext}", str(eng["allowed"][f"{k}_implicit"]))
    rep.check(eng["allowed"]["legal_newTxt_new"] == ["가능", "가능"], "예외 문구: legal 가능/가능", str(eng["allowed"]["legal_newTxt_new"]))
    rep.check(eng["allowed"]["inherit_newTxt_extend"][1] == "승계 계약 종료일까지", "예외 문구: inherit 연장 승계 종료일까지")
    rep.check(eng["allowed"]["move_newTxt_extend"][1].startswith("단기"), "예외 문구: move 연장 단기")
    rep.check(eng["allowed"]["committee_newTxt_new"][0].startswith("가능"), "예외 문구: committee 신규 가능(심사)")

    # HF 한도
    lim_cases = [
        {"houses": "one", "region": "metro", "hregion": "metro", "deposit": 30000, "used": 0, "assessed": 22500, "debt": 0, "loan": 24000},
        {"houses": "one", "region": "metro", "hregion": "other", "deposit": 30000, "used": 0, "assessed": 22500, "debt": 0, "loan": 24000},
        {"houses": "none", "region": "metro", "deposit": 30000, "used": 0, "assessed": 22500, "debt": 0, "loan": 24000},
        {"houses": "none", "region": "other", "deposit": 30000, "used": 0, "assessed": 22500, "debt": 0, "loan": 24000},
        {"houses": "none", "region": "metro", "deposit": 30000, "used": 5000, "assessed": 22500, "debt": 0, "loan": 24000},
        {"houses": "none", "region": "other", "deposit": 60000, "used": 0, "assessed": 40000, "debt": 0, "loan": 40000},
        {"houses": "one", "region": "metro", "hregion": "metro", "deposit": 90000, "used": 0, "assessed": 22500, "debt": 0, "loan": 24000},
        {"houses": "one", "region": "metro", "hregion": "other", "deposit": 30000, "used": 0, "assessed": 10000, "debt": 0, "loan": 24000},
        {"houses": "one", "region": "other", "hregion": "metro", "deposit": 50000, "used": 0, "assessed": 50000, "debt": 10000, "loan": 24000},
        {"houses": "many", "region": "metro", "deposit": 30000, "used": 0, "assessed": 22500, "debt": 0, "loan": 24000},
    ]
    for i, c in enumerate(lim_cases):
        exp = hf_ref(c)
        got = eng["limits"][i]
        same = all(got[k] == exp[k] for k in ("item1", "item2", "item3", "rawMin", "adjusted", "loanByRatio", "loan"))
        rep.check(same, f"한도: 케이스 #{i} 3가지·8/9·대출", f"got={got} exp={exp}")
        rep.check(got["eligible"] == (c["houses"] != "many"), f"한도: 케이스 #{i} 대상 여부")
    # 대표 수치 확인
    rep.check(eng["limits"][0]["adjusted"] == 16000 and eng["limits"][0]["loan"] == 20000 and eng["limits"][0]["capApplied"], "한도: 1주택 수도권·규제 → 보증 1억 6,000만 · 대출 2억(공통 상한)")
    rep.check(eng["limits"][1]["adjusted"] == 17777, "한도: 1주택 보유 그 외 2억 × 8/9(임차 수도권) = 1억 7,777만", str(eng["limits"][1]["adjusted"]))
    rep.check(eng["limits"][2]["adjusted"] == 20000 and eng["limits"][2]["loan"] == 25000, "한도: 무주택 수도권 2억 2,500만 × 8/9 = 2억 → 대출 2억 5,000만", str(eng["limits"][2]))
    rep.check(eng["limits"][6]["overDeposit"] is True, "한도: 임차보증금 9억 → 7억 초과 경고")
    rep.check(eng["limits"][9]["eligible"] is False and eng["limits"][9]["loan"] == 0, "한도: 다주택 → 대상 아님·0")

    # DSR 경계
    dsr_cases = [
        (5000, 5000, 6000), (5000, 5000, 6001), (5000, 5000, 6500), (5000, 5000, 6501), (5000, 5000, 6600),
        (4000, 4500, 6500), (8000, 5000, 7000), (6000, 6000, 8400), (5000, 6000, 5500), (5000, 5000, 5000),
        (3000, 3000, 5000), (3000, 3000, 4000), (0, 5000, 6000), (6000, 6000, 7800), (6000, 6000, 7801),
    ]
    for (y2, y1, y0), got in zip(dsr_cases, eng["dsr"]):
        exp = dsr_ref(y2, y1, y0)
        ok = got["mode"] == exp["mode"] and abs(got["recog"] - exp["recog"]) < 1e-6
        rep.check(ok, f"DSR 소득: ({y2},{y1},{y0}) → {exp['mode']} {exp['recog']:.2f}", f"got={got}")
    rep.check(eng["dsr"][0]["mode"] == "one" and eng["dsr"][0]["recog"] == 6000, "DSR 경계: 20.0%는 최근 1년")
    rep.check(eng["dsr"][1]["mode"] == "two", "DSR 경계: 20% 초과 → 2년 평균")
    rep.check(eng["dsr"][2]["mode"] == "two" and eng["dsr"][2]["recog"] == 5750, "DSR 경계: 30.0%는 2년 평균(5,750)")
    rep.check(eng["dsr"][3]["mode"] == "three", "DSR 경계: 30% 초과 → 2·3년 중 작은 값")
    rep.check(abs(eng["dsr"][6]["recog"] - 6000) < 1e-6, "DSR 예시: 8,000/5,000/7,000 → 2년 평균 6,000", str(eng["dsr"][6]))
    rep.check(abs(eng["dsr"][7]["recog"] - 6800) < 1e-6, "DSR 예시: 6,000/6,000/8,400 → 3년 평균 6,800", str(eng["dsr"][7]))
    rep.check(eng["dsr"][8]["mode"] == "one" and eng["dsr"][8]["recog"] == 5500, "DSR: 소득 감소 → 최근 1년")
    rep.check(eng["dsr"][9]["mode"] == "one", "DSR: 변동 없음 → 최근 1년")
    rep.check(eng["dsr"][11]["mode"] == "three" and abs(eng["dsr"][11]["recog"] - 3333.3333) < 0.01, "DSR: 3,000→4,000 (+33%) → three 3,333.33", str(eng["dsr"][11]))
    rep.check(abs(eng["dsr"][4]["recog"] - 5533.3333) < 0.01, "DSR 기본: 5,000/5,000/6,600 → 5,533.33", str(eng["dsr"][4]))
    rep.check(eng["dsr"][13]["mode"] == "two" and abs(eng["dsr"][13]["recog"] - 6900) < 1e-6, "DSR 경계: 6,000/6,000/7,800 (30.0%) → 2년 평균 6,900")
    rep.check(eng["dsr"][14]["mode"] == "three", "DSR 경계: 6,000/6,000/7,801 (30.02%) → three")
    rep.check(abs(eng["dsrSum"]["interest"] - 1080) < 1e-9 and abs(eng["dsrSum"]["dsr"] - 19.51807228915663) < 1e-6, "DSR 비율: 연 이자 1,080만 / 5,533.33 = 19.52%", str(eng["dsrSum"]))
    rep.check(abs(eng["dsrSum"]["maxInterest"] - 2213.3333) < 0.01, "DSR 이자 상한: 5,533.33 × 40% = 2,213.33", str(eng["dsrSum"]))
    rep.check(abs(eng["dsrSum2"]["dsr"] - 1800 / 5533.3333 * 100) < 1e-6, "DSR 2금융: 대출 3억·금리 6% → 32.53%", str(eng["dsrSum2"]))

    # 묵시적 갱신 경계
    mats = ["2026-08-12", "2026-08-13", "2026-12-31", "2027-01-01", "2027-01-31", "2027-02-15", "2027-02-27", "2027-02-28", "2027-03-01", "2027-03-31", "2027-04-30"]
    for m, got in zip(mats, eng["implicit"]):
        exp = implicit_ref(m)
        ok = got["start"] == exp["start"] and got["deemed"] == exp["deemed"] and got["ok"] == exp["ok"] and got["bucket"] == exp["bucket"]
        rep.check(ok, f"묵시적: 만기 {m} → 간주 {exp['deemed']} ok={exp['ok']} {exp['bucket']}", f"got={got}")
    got = {g["m"]: g for g in eng["implicit"]}
    rep.check(got["2027-02-27"]["deemed"] == "2026-12-28" and got["2027-02-27"]["ok"] is True, "묵시적 마지막 만기: 2027-02-27 → 간주 2026-12-28 ✓")
    rep.check(got["2027-02-28"]["deemed"] == "2027-01-01" and got["2027-02-28"]["ok"] is False, "묵시적 탈락: 2027-02-28 → 간주 2027-01-01 ✕")
    rep.check(got["2027-01-31"]["deemed"] == "2026-12-01", "묵시적 월말: 만기 2027-01-31 → 시작 2027-02-01 → 간주 2026-12-01", got["2027-01-31"]["deemed"])
    rep.check(got["2026-08-13"]["bucket"] == "old" and got["2026-08-12"]["bucket"] == "before", "묵시적 구간: 8-13부터 종전 만기 도래")

    # D-day
    rep.check(eng["dday"]["2026-12-20"]["days"] == 11, "D-day: 2026-12-20 → D-11", str(eng["dday"]["2026-12-20"]))
    rep.check(eng["dday"]["2026-12-31"]["days"] == 0, "D-day: 2026-12-31 → D-0")
    rep.check(eng["dday"]["2027-01-01"]["days"] == -1, "D-day: 2027-01-01 → 시행 다음 날")
    print("  · 엔진 대조: 보증비율 12 · 제한 판정 8 · 예외 18 · 한도 10 · DSR 15 · 묵시적 11 · D-day 4")



def goto_retry(pg, url, **kw):
    """GitHub Pages 새 인증서 전파 중 간헐적 TLS 오류 대비 재시도."""
    last = None
    for _ in range(4):
        try:
            return pg.goto(url, **kw)
        except Exception as e:  # noqa: BLE001
            last = e
            pg.wait_for_timeout(1500)
    raise last


# ── 브라우저 검사 ─────────────────────────────────────────────────────────
class Server(socketserver.TCPServer):
    allow_reuse_address = True


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    httpd = Server(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def num_fmt(n: int) -> str:
    return f"{n:,}만원"


def browser_checks(base: str, rep: Report, live: bool):
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--force-color-profile=srgb"])
        ctx = b.new_context(viewport={"width": 1440, "height": 950}, device_scale_factor=1, locale="ko-KR")
        pg = ctx.new_page()
        errs, hosts = [], set()

        def on_req(r):
            u = re.match(r"https?://([^/]+)", r.url)
            if u:
                hosts.add(u.group(1).split(":")[0])
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("request", on_req)
        goto_retry(pg, base, wait_until="load")
        pg.wait_for_timeout(900)

        rep.check(not errs, "브라우저: 콘솔·페이지 오류 0", str(errs[:3]))
        ext = hosts - {"127.0.0.1", "cdn.jsdelivr.net", "jeonse.pickteller.com", "customs.pickteller.com", "hjj33776-lgtm.github.io"}
        rep.check(not ext, "브라우저: 외부 요청은 웹폰트뿐", str(sorted(ext)))

        eng = pg.evaluate(ENGINE_JS)
        engine_checks(eng, rep)

        # ── 기본 화면 (1주택 · 수도권·규제 · 신규 · 아파트 · 타인 임대 · 실거주 없음 · 예외 없음) ──
        rep.check("원칙 금지" in pg.inner_text("#v-main"), "기본: 판정 원칙 금지", pg.inner_text("#v-main"))
        rep.check("비거주 1주택자 3요건 모두 해당" in pg.inner_text("#v-sub"), "기본: 3요건 모두 해당 안내", pg.inner_text("#v-sub")[:80])
        vch = pg.inner_text("#v-chips")
        rep.check("undefined" not in vch and "비거주 1주택 제한 대상" in vch, "기본: 결과 칩(비거주 1주택 제한 대상)", vch)
        rep.check("금융 자문이 아니에요" in pg.inner_text("#verdict"), "기본: 결과 카드 금융 자문 고지")
        rep.check("금감원 2026-12-11 시행세칙 개정 예고안" in pg.inner_text("#verdict"), "기본: 결과 카드 DSR 예고안 라벨")
        rep.check(pg.inner_text("#k-ratio") == "70%", "기본: KPI 2027 보증비율 70%", pg.inner_text("#k-ratio"))
        rep.check(pg.inner_text("#k-guar") == "1억 6,800만원", "기본: KPI 보증액 1억 6,800만원", pg.inner_text("#k-guar"))
        rep.check(pg.inner_text("#k-bank") == "7,200만원", "기본: KPI 은행 몫 7,200만원", pg.inner_text("#k-bank"))
        rep.check(pg.inner_text("#k-limit") == "1억 6,000만원", "기본: KPI HF 보증한도 1억 6,000만원", pg.inner_text("#k-limit"))
        rep.check("① 보증과목별" in pg.inner_text("#k-limit-s"), "기본: KPI 한도 최소 ① 보증과목별", pg.inner_text("#k-limit-s"))
        ratio_txt = pg.inner_text("#ratio-rows")
        rep.check("1억 9,200만원" in ratio_txt and "4,800만원" in ratio_txt, "기본: 카드① 2026 보증액·은행 몫", ratio_txt[:80])
        rep.check("1억 6,800만원" in ratio_txt and "7,200만원" in ratio_txt, "기본: 카드① 2027 보증액·은행 몫")
        rep.check("비거주 1주택자" in pg.inner_text("#ratio-warn"), "기본: 카드① 제한 경고 표시")
        rep.check("보증비율은 한도 계수가 아니에요" in pg.inner_text(".result"), "기본: 보증비율≠한도계수 고지")
        rep.check("제한 대상 — 3요건 모두 해당" in pg.inner_text("#rest-badge"), "기본: 카드② 배지", pg.inner_text("#rest-badge"))
        req = pg.inner_text("#req-list")
        rep.check(req.count("해당") == 3, "기본: 카드② 3요건 모두 해당", req[:80])
        eo = pg.inner_text("#exc-out")
        rep.check("불가" in eo and "신규 대출" in eo and "만기 연장" in eo, "기본: 카드② 신규·연장 불가", eo[:80])
        rep.check("법적 의무에 따른 실거주 예정" in pg.inner_text("#exc-table") and "여신심사위원회" in pg.inner_text("#exc-table"), "기본: 카드② 예외 5가지 표")
        lim_txt = pg.inner_text("#lim-list")
        rep.check("1억 8,000만원" in lim_txt and "2억 4,000만원" in lim_txt and "2억 2,500만원" in lim_txt, "기본: 카드③ 한도 3가지", lim_txt[:100])
        rep.check(pg.locator("#lim-list .lim-row.is-min .lr-n").inner_text() == "1", "기본: 카드③ 최소값 = ① 보증과목별")
        rep.check("1억 6,000만원" in pg.inner_text("#lim-89"), "기본: 카드③ 8/9 적용 1억 6,000만원", pg.inner_text("#lim-89"))
        rep.check("2억" in pg.inner_text("#lim-loan") and "2억 2,857만원" in pg.inner_text("#lim-loan"), "기본: 카드③ 대출 가능액 2억 2,857만→2억", pg.inner_text("#lim-loan"))
        dsr_txt = pg.inner_text("#dsr-grid")
        rep.check("+32.0%" in dsr_txt and "5,533만원" in dsr_txt and "6,600만원" in dsr_txt and "19.5%" in dsr_txt, "기본: 카드④ 상승률·인정소득·현재·DSR", dsr_txt[:120])
        rep.check("금감원 2026-12-11 시행세칙 개정 예고안" in pg.inner_text(".result"), "기본: 카드④ 예고안 라벨 고정")
        rep.check("원금을 빼고 이자만 반영" in pg.inner_text("#dsr-note"), "기본: 카드④ 전세대출 DSR 이자만 안내")
        rep.check("2년 평균 5,800만원" in dsr_txt and "3년 평균 5,533만원" in dsr_txt, "기본: 카드④ 2년·3년 평균 표시", dsr_txt[:160])
        rep.check("6,533만원" not in dsr_txt and "1,067만원" in pg.inner_text("#dsr-cmp"), "기본: 카드④ 현재 대비 감소액", pg.inner_text("#dsr-cmp")[:120])

        # ── 경과조치 D-day·묵시적 갱신 ──
        today = datetime.date.today()
        exp_days = (datetime.date(2026, 12, 31) - today).days
        exp_d = f"D-{exp_days}" if exp_days > 0 else ("D-DAY" if exp_days == 0 else "시행 중")
        rep.check(pg.inner_text("#dl-days").strip() == exp_d, f"경과조치: 오늘 기준 {exp_d}", pg.inner_text("#dl-days"))
        rep.check(pg.inner_text("#dl-today").strip() == today.isoformat(), "경과조치: 오늘 날짜 표시", pg.inner_text("#dl-today"))
        rep.check("hero-dday" not in pg.content() or exp_d in pg.inner_text("#hero-dday"), "경과조치: 히어로 D-day", pg.inner_text("#hero-dday"))
        mat = pg.inner_text("#mat-out")
        rep.check("2027-02-15" in mat and "2027-02-16" in mat and "2026-12-16" in mat, "묵시적 기본(2027-02-15): 간주 2026-12-16", mat[:160])
        rep.check("묵시적 갱신이면 종전 기준 가능" in pg.inner_text("#mat-verdict"), "묵시적 기본: 판정", pg.inner_text("#mat-verdict")[:80])
        pg.click('.qchip[data-mat="2027-02-27"]'); pg.wait_for_timeout(150)
        rep.check("2026-12-28" in pg.inner_text("#mat-out") and "종전 기준 가능" in pg.inner_text("#mat-verdict"), "묵시적 마지막(2027-02-27): 간주 2026-12-28 가능", pg.inner_text("#mat-out")[:120])
        pg.click('.qchip[data-mat="2027-02-28"]'); pg.wait_for_timeout(150)
        rep.check("2027-01-01" in pg.inner_text("#mat-out") and "새 기준 적용" in pg.inner_text("#mat-verdict"), "묵시적 탈락(2027-02-28): 새 기준", pg.inner_text("#mat-verdict")[:80])
        pg.click('.qchip[data-mat="2026-12-31"]'); pg.wait_for_timeout(150)
        rep.check("종전 규정 연장 심사 가능" in pg.inner_text("#mat-verdict"), "경과조치 만기 2026-12-31: 종전 규정 연장 심사", pg.inner_text("#mat-verdict")[:80])
        pg.fill("#maturity", "2027-01-31"); pg.wait_for_timeout(200)
        rep.check("2026-12-01" in pg.inner_text("#mat-out"), "묵시적 월말: 만기 2027-01-31 → 간주 2026-12-01", pg.inner_text("#mat-out")[:120])
        dgrid = pg.inner_text(".deadline-grid")
        rep.check("계약금 납부" in dgrid and "전산 접수" in dgrid and "증액분" in dgrid and "갱신계약서" in dgrid and "보증 신청" in dgrid, "경과조치: 5가지 카드 문구")

        # ── 조작: 무주택 ──
        pg.click('.opt[data-houses="none"]'); pg.wait_for_timeout(150)
        rep.check(pg.inner_text("#k-ratio") == "80%", "조작: 무주택 → 2027 보증비율 80% 유지", pg.inner_text("#k-ratio"))
        rep.check(pg.inner_text("#k-guar") == "1억 9,200만원", "조작: 무주택 → 보증액 1억 9,200만원")
        rep.check("현행 유지" in pg.inner_text("#v-main") and "무주택자는" in pg.inner_text("#v-sub"), "조작: 무주택 판정 현행 유지", pg.inner_text("#v-main"))
        rep.check(pg.locator("#step-owner").is_hidden(), "조작: 무주택 → 1주택 상세 숨김")
        rep.check("해당 없음 — 무주택" in pg.inner_text("#rest-badge"), "조작: 무주택 → 제한 해당 없음", pg.inner_text("#rest-badge"))
        rep.check(pg.inner_text("#k-limit") == "2억원", "조작: 무주택 수도권 HF 한도 2억(2억 2,500만×8/9)", pg.inner_text("#k-limit"))
        rep.check("2억 5,000만원" in pg.inner_text("#lim-loan"), "조작: 무주택 수도권 대출 가능액 2억 5,000만원", pg.inner_text("#lim-loan"))

        # ── 조작: 다주택 ──
        pg.click('.opt[data-houses="many"]'); pg.wait_for_timeout(150)
        rep.check(pg.inner_text("#k-ratio") == "제한", "조작: 다주택 → 보증 제한", pg.inner_text("#k-ratio"))
        rep.check("다주택" in pg.inner_text("#rest-badge"), "조작: 다주택 배지", pg.inner_text("#rest-badge"))
        rep.check("보증 대상이 아니에요" in pg.inner_text("#lim-list"), "조작: 다주택 → HF 보증 대상 아님", pg.inner_text("#lim-list")[:80])
        rep.check("다주택" in pg.inner_text("#v-main"), "조작: 다주택 판정", pg.inner_text("#v-main"))

        # ── 조작: 1주택 + 실거주 이력 있음 → 제한 아님(보증비율 인하만) ──
        pg.click('.opt[data-houses="one"]'); pg.click('.opt[data-live="ever"]'); pg.wait_for_timeout(150)
        rep.check("보증비율" in pg.inner_text("#v-main") and "80% → 70%" in pg.inner_text("#v-main"), "조작: 1주택·실거주 이력 → 보증비율 인하", pg.inner_text("#v-main"))
        rep.check("해당 없음 — 3요건 중 일부 미충족" in pg.inner_text("#rest-badge"), "조작: 실거주 이력 → 일부 미충족", pg.inner_text("#rest-badge"))
        rep.check(pg.locator("#exc-field").is_hidden(), "조작: 제한 대상 아니면 예외 사유 숨김")
        rep.check("제한 대상 아님" in pg.inner_text("#exc-out"), "조작: 제한 대상 아님 판정", pg.inner_text("#exc-out")[:80])

        # ── 조작: 목적별·예외별 ──
        pg.click('.opt[data-live="never"]'); pg.wait_for_timeout(120)
        pg.click('.opt[data-purpose="extend"]'); pg.wait_for_timeout(120)
        rep.check("원칙 금지" in pg.inner_text("#v-main") and "만기 연장" in pg.inner_text("#v-sub"), "조작: 만기 연장 + 예외 없음 → 금지", pg.inner_text("#v-sub")[:80])
        pg.select_option("#exception", "legal"); pg.wait_for_timeout(150)
        rep.check("예외로 가능" in pg.inner_text("#v-main") and "만기 연장" in pg.inner_text("#v-main"), "조작: 예외① → 만기 연장 가능", pg.inner_text("#v-main"))
        pg.click('.opt[data-purpose="new"]'); pg.wait_for_timeout(150)
        rep.check("예외로 가능" in pg.inner_text("#v-main") and "신규 대출" in pg.inner_text("#v-main"), "조작: 예외① → 신규 대출 가능", pg.inner_text("#v-main"))
        pg.select_option("#exception", "inherit"); pg.wait_for_timeout(150)
        rep.check("불가" in pg.inner_text("#v-main") and "신규 대출" in pg.inner_text("#v-main") and "만기연장만" in pg.inner_text("#v-main"), "조작: 예외② + 신규 → 불가(연장만)", pg.inner_text("#v-main"))
        pg.click('.opt[data-purpose="extend"]'); pg.wait_for_timeout(150)
        rep.check("조건부" in pg.inner_text("#v-main"), "조작: 예외② + 연장 → 조건부", pg.inner_text("#v-main"))
        pg.select_option("#exception", "deposit"); pg.wait_for_timeout(120)
        rep.check("예외" in pg.inner_text("#v-main") and "만기 연장" in pg.inner_text("#v-main"), "조작: 예외③ → 연장 가능", pg.inner_text("#v-main"))
        pg.click('.opt[data-purpose="implicit"]'); pg.wait_for_timeout(120)
        rep.check("묵시적 갱신" in pg.inner_text("#v-main"), "조작: 묵시적 갱신 목적 라벨", pg.inner_text("#v-main"))
        pg.select_option("#exception", "move"); pg.wait_for_timeout(120)
        rep.check("조건부" in pg.inner_text("#v-main"), "조작: 예외④ → 단기 조건부", pg.inner_text("#v-main"))
        pg.select_option("#exception", "committee"); pg.wait_for_timeout(120)
        rep.check("예외로 가능" in pg.inner_text("#v-main"), "조작: 예외⑤ → 가능(심사)", pg.inner_text("#v-main"))

        # ── 조작: 지역 '그 외' → 1주택 90→80, 8/9 없음 ──
        pg.click('.opt[data-purpose="new"]'); pg.select_option("#exception", "none"); pg.click('.opt[data-region="other"]'); pg.wait_for_timeout(150)
        rep.check(pg.inner_text("#k-ratio") == "80%", "조작: 1주택 그 외 지역 → 2027 80%", pg.inner_text("#k-ratio"))
        rt2 = pg.inner_text("#ratio-rows")
        rep.check("90%" in rt2 and "80%" in rt2, "조작: 1주택 그 외 → 카드① 2026 90% vs 2027 80%", rt2[:100])
        rep.check("1억 9,200만원" in pg.inner_text("#k-guar"), "조작: 그 외 지역 2027 보증액 2억 4,000만 × 80% = 1억 9,200만원", pg.inner_text("#k-guar"))
        rep.check("8/9를 적용하지 않아요" in pg.inner_text("#lim-89"), "조작: 그 외 지역 → 8/9 없음", pg.inner_text("#lim-89"))

        # ── 조작: 금액 변경·loan80·리셋 ──
        pg.click('.opt[data-region="metro"]'); pg.wait_for_timeout(120)
        pg.fill("#deposit", "40000"); pg.wait_for_timeout(150)
        pg.click("#loan80"); pg.wait_for_timeout(150)
        st = pg.evaluate("window.JeonseThreshold.state()")
        rep.check(st["deposit"] == 40000 and st["loan"] == 32000, "조작: 대출 = 보증금 × 80% → 32,000", str(st["loan"]))
        rep.check("2억 2,400만원" in pg.inner_text("#ratio-rows"), "조작: 대출 3억 2,000만 × 70% = 2억 2,400만", pg.inner_text("#ratio-rows")[:120])
        pg.fill("#inc0", "6000"); pg.wait_for_timeout(150)
        rep.check("+20.0%" in pg.inner_text("#dsr-grid") and "최근 1년 소득" in pg.inner_text("#dsr-grid"), "조작: 소득 6,000(20.0%) → 최근 1년", pg.inner_text("#dsr-grid")[:100])
        pg.fill("#inc0", "6500"); pg.wait_for_timeout(150)
        rep.check("2년 평균" in pg.inner_text("#dsr-grid"), "조작: 소득 6,500(30.0%) → 2년 평균", pg.inner_text("#dsr-grid")[:100])
        pg.select_option("#dsrcap", "50"); pg.wait_for_timeout(120)
        rep.check("상한 50%" in pg.inner_text("#dsr-bar"), "조작: DSR 2금융권 50%", pg.inner_text("#dsr-bar")[:80])
        pg.click("#reset"); pg.wait_for_timeout(200)
        st = pg.evaluate("window.JeonseThreshold.state()")
        rep.check(st["houses"] == "one" and st["deposit"] == 30000 and st["loan"] == 24000 and st["inc0"] == 6600 and st["dsrcap"] == 40 and st["maturity"] == "2027-02-15", "조작: 리셋 → 기본값", str(st))
        rep.check("원칙 금지" in pg.inner_text("#v-main"), "조작: 리셋 후 기본 판정")

        # ── 체크리스트 저장(localStorage) + 새로고침 후 유지 ──
        pg.check("#cl1"); pg.wait_for_timeout(120)
        rep.check(pg.inner_text("#cl-count").startswith("1 / 10"), "체크리스트: 1/10 완료", pg.inner_text("#cl-count"))
        ls = pg.evaluate("localStorage.getItem('jeonse.checks.v1')")
        rep.check(ls is not None and "true" in ls, "체크리스트: localStorage 저장", str(ls))
        pg.reload(wait_until="load"); pg.wait_for_timeout(600)
        rep.check(pg.is_checked("#cl1"), "체크리스트: 새로고침 후 유지")
        pg.click("#cl-reset"); pg.wait_for_timeout(120)
        rep.check(pg.inner_text("#cl-count").startswith("0 / 10"), "체크리스트: 비우기", pg.inner_text("#cl-count"))
        pg.evaluate("localStorage.removeItem('jeonse.checks.v1')")

        # ── 해시 딥링크 복원 ──
        deep = "#v=1&h=one&r=other&p=extend&ht=apt&hr=metro&rn=other&lv=never&ex=move&dp=20000&ln=10000&us=500&i2=4000&i1=4500&i0=6500&cr=50&rt=5&as=15000&db=200&mt=2027-02-27"
        goto_retry(pg, base + deep, wait_until="load"); pg.wait_for_timeout(600)
        st = pg.evaluate("window.JeonseThreshold.state()")
        rep.check(st["region"] == "other" and st["purpose"] == "extend" and st["exception"] == "move" and st["deposit"] == 20000 and st["loan"] == 10000 and st["used"] == 500 and st["dsrcap"] == 50 and st["maturity"] == "2027-02-27", "해시: 딥링크 복원", str(st))
        rep.check("2026-12-28" in pg.inner_text("#mat-out"), "해시: 딥링크 만기 2027-02-27 → 2026-12-28", pg.inner_text("#mat-out")[:80])

        # ── 인쇄 미리보기 ──
        goto_retry(pg, base, wait_until="load"); pg.wait_for_timeout(600)
        pg.emulate_media(media="print"); pg.wait_for_timeout(200)
        disp = pg.evaluate("""() => {
          const g = s => getComputedStyle(document.querySelector(s)).display;
          return {top:g('.top'), form:g('.form-panel'), verdict:g('.verdict'), cards:g('#lim-list'), mat:g("#mat-out"),
                  head:g('.print-head'), mate:g('.pf-mate-wrap'), faq:g('#faq'), prep:g('#prepare'), sources:g('#sources'), foot:g('.foot'),
                  deadline:g('#deadline'), changed:g('#changed'), dday:g('.dday-band')};
        }""")
        rep.check(disp["top"] == "none" and disp["form"] == "none" and disp["mate"] == "none" and disp["foot"] == "none" and disp["faq"] == "none" and disp["sources"] == "none",
                  "인쇄: 조작·내비·FAQ·출처·푸터 숨김", str(disp))
        rep.check(disp["verdict"] != "none" and disp["cards"] != "none" and disp["mat"] != "none" and disp["head"] != "none" and disp["prep"] != "none" and disp["deadline"] != "none" and disp["changed"] != "none",
                  "인쇄: 결과·한도·경과조치·변경표·체크리스트·머리말 표시", str(disp))
        pdf = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
        goto_retry(pdf, base, wait_until="load"); pdf.wait_for_timeout(600)
        pdf.emulate_media(media="print"); pdf.wait_for_timeout(200)
        pdf_path = ROOT / "screenshots" / ("print_live.pdf" if live else "print_local.pdf")
        pdf_path.parent.mkdir(exist_ok=True)
        pdf.pdf(path=str(pdf_path), format="A4", print_background=True, margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})
        data = pdf_path.read_bytes()
        pages = len(re.findall(rb"/Type\s*/Page[^s]", data))
        rep.check(pages >= 1, "인쇄: PDF 생성", f"{pages}쪽 {len(data)}B")
        print(f"  · 인쇄 PDF: {pdf_path.name} {pages}쪽 {len(data)//1024}KB")
        ctx.close()

        # ── 폭별 넘침·잘림·콘솔 ──
        for w in (320, 360, 390, 412, 768, 1280, 1440):
            c = b.new_context(viewport={"width": w, "height": 900}, device_scale_factor=1, locale="ko-KR",
                              is_mobile=w < 700, has_touch=w < 700)
            q = c.new_page()
            e2 = []
            q.on("console", lambda m: e2.append(m.text) if m.type == "error" else None)
            q.on("pageerror", lambda e: e2.append(str(e)))
            goto_retry(q, base, wait_until="load")
            q.wait_for_timeout(700)
            sw = q.evaluate("document.documentElement.scrollWidth")
            iw = q.evaluate("window.innerWidth")
            rep.check(sw <= iw, f"폭 {w}px: 가로 스크롤 없음", f"scrollWidth={sw} innerWidth={iw}")
            rep.check(not e2, f"폭 {w}px: 콘솔 오류 0", str(e2[:2]))
            over = q.evaluate("""() => {
              const vw = window.innerWidth, bad = [];
              const skip = el => el.closest('.sources-wrap,.cmp-wrap,.tablewrap,.exc-table,.skip,svg');
              document.querySelectorAll('body *').forEach(el => {
                if (skip(el)) return;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                const r = el.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) return;
                if (r.right > vw + 1.5 || r.left < -1.5) {
                  const id = el.id ? '#' + el.id : (typeof el.className === 'string' && el.className ? '.' + el.className.split(' ')[0] : el.tagName);
                  bad.push(id + '[' + Math.round(r.left) + ',' + Math.round(r.right) + ']');
                }
              });
              return bad.slice(0, 8);
            }""")
            rep.check(not over, f"폭 {w}px: 화면 밖으로 넘친 요소 0", str(over))
            clipped = q.evaluate("""() => {
              const bad = [];
              document.querySelectorAll('body *').forEach(el => {
                if (el.closest('.sources-wrap,.cmp-wrap,.tablewrap,.exc-table,.pf-family,.kpi,.lim-row,.dsr-box,.mat-box')) return;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                if (el.children.length > 0) return;
                if ((cs.overflowX === 'hidden' || cs.overflowX === 'clip') && cs.textOverflow !== 'ellipsis' && el.scrollWidth > el.clientWidth + 1.5) {
                  const id = el.id ? '#' + el.id : (typeof el.className === 'string' && el.className ? '.' + el.className.split(' ')[0] : el.tagName);
                  bad.push(id + ' ' + el.scrollWidth + '>' + el.clientWidth);
                }
              });
              return bad.slice(0, 8);
            }""")
            rep.check(not clipped, f"폭 {w}px: 글자 잘림(overflow hidden) 0", str(clipped))
            # 요소 겹침(헤더·버튼·카드) — 주요 컨트롤이 서로 겹치지 않는지
            overlap = q.evaluate("""() => {
              const sels = ['.top-in .brand', '.top .btn.sm', '#v-main', '#v-sub', '#k-ratio', '#k-guar', '#k-bank', '#k-limit'];
              const rs = [];
              for (const s of sels) { const el = document.querySelector(s); if (!el) continue; const r = el.getBoundingClientRect(); if (r.width && r.height) rs.push([s, r]); }
              const bad = [];
              for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) {
                const a = rs[i][1], b = rs[j][1];
                const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
                const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
                if (ox > 2 && oy > 2) bad.push(rs[i][0] + '×' + rs[j][0]);
              }
              return bad;
            }""")
            rep.check(not overlap, f"폭 {w}px: 주요 요소 겹침 0", str(overlap))
            c.close()
        b.close()


def main() -> int:
    args = sys.argv[1:]
    live = "--live" in args
    base = LIVE
    if live:
        idx = args.index("--live")
        if len(args) > idx + 1 and args[idx + 1].startswith("http"):
            base = args[idx + 1]
        if not base.endswith("/"):
            base += "/"
    rep = Report()
    if live:
        last = None
        for _ in range(5):
            try:
                with urllib.request.urlopen(base, timeout=30) as r:
                    html = r.read().decode("utf-8", "replace")
                    rep.check(r.status == 200, "라이브: HTTP 200", str(r.status))
                last = None
                break
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(2)
        if last is not None:
            rep.check(False, "라이브: HTML 가져오기", repr(last))
            html = ""
    else:
        html = (ROOT / "index.html").read_text(encoding="utf-8")
    static_checks(html, rep)

    httpd = None
    if live:
        browser_checks(base, rep, True)
    else:
        httpd = serve()
        try:
            browser_checks(f"http://127.0.0.1:{PORT}/index.html", rep, False)
        finally:
            httpd.shutdown()

    print(f"\n{'[LIVE] ' if live else '[LOCAL] '}{base}")
    print(f"PASS {rep.passed} / FAIL {len(rep.failed)}")
    for f in rep.failed[:80]:
        print("  FAIL:", f)
    return 1 if rep.failed else 0


if __name__ == "__main__":
    sys.exit(main())
