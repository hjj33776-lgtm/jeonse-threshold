#!/usr/bin/env python3
"""전세문턱(JEONSE THRESHOLD) 빌드 — index.src.html + assets + 공방 공통 레이어 → index.html.

사용: python3 work/venture/jeonse/build.py
"""
from __future__ import annotations

import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import pf_mate as M  # noqa: E402
from brand_marks import mark  # noqa: E402

DOMAIN = "https://jeonse.pickteller.com/"
HERE = "jeonse"

# 딸깍공방 23칩(22개 도구 + 허브). 순서·표기는 brand_sync.TOOLS 와 같다.
TOOLS = [
    ("tax", "환급시계", "tax", "TAXCLOCK"),
    ("forms", "서식자판기", "forms", "FORMS"),
    ("quote", "견적방패", "quote", "QUOTE SHIELD"),
    ("payout", "정산저울", "payout", "PAYOUT SCALE"),
    ("seller", "팔면얼마", "seller", "SELLER FEE"),
    ("homeshop", "진짜총액", "homeshop", "REAL PRICE"),
    ("care", "효도영수증", "care", "CARE BENEFIT"),
    ("stay", "요양갈림길", "stay", "CARE FORK"),
    ("pension", "연금 출발선", "pension", "PENSION START"),
    ("chairstack", "ChairStack", "chairstack", "DENTAL STACK"),
    ("lens", "혜택돋보기", "benefit", "BENEFIT LENS"),
    ("saju", "팔자나침반", "saju", "PALJA COMPASS"),
    ("vitals", "건강계기판", "vitals", "VITALS GAUGE"),
    ("imo", "이모딱지", "imo", "IMO DDAKJI"),
    ("exit", "퇴사나침반", "exit", "EXIT COMPASS"),
    ("lighthouse", "간병등대", "lighthouse", "CARE LIGHTHOUSE"),
    ("jeonse", "전세문턱", "jeonse", "JEONSE THRESHOLD"),
    ("customs", "직구통관체크", "customs", "CUSTOMS PASS"),
    ("rental", "보편문턱", "rental", "RENTAL THRESHOLD"),
    ("alba", "알바보험돋보기", "alba", "ALBA INSURANCE"),
    ("relocate", "이전수당", "move", "RELOCATE BENEFIT"),
    ("implant", "임플란트 문턱", "implant", "IMPLANT GATE"),
    ("hub", "딸깍공방", "pickteller.com", "PICKTELLER LAB"),
]

MATE_LINE = ("보유 주택 수·전세 집 지역·대출 목적만 고르면 <b>2027년 보증비율·비거주 제한·한도·DSR</b>까지 "
             "네 장으로 판정해 줄게요. 2026-12-31 경과조치 마감도 같이 챙겨요")
MATE_NOTE = ("금융위 2026-08-13 대책·행정지도 기준(2027-01-01 시행)이에요. DSR 소득산정은 "
             "<b>금감원 2026-12-11 시행세칙 개정 예고안</b>(2027-01-25 예정)이라 확정 시 바뀔 수 있어요. "
             "금융 자문이 아니고 실제 한도·승인은 은행·보증기관 심사로 정해져요.")
MATE_WORDS = [
    ("보증비율", "은행이 대출을 못 받았을 때 보증기관(HF·HUG·SGI)이 은행에 대신 갚아주는 몫. "
                 "1주택자는 2027-01-01부터 수도권·규제 <b>70%</b>, 그 외 <b>80%</b>로 내려가요(무주택 80/90 유지)."),
    ("보증액 · 은행 몫", "보증액 = 대출금 × 보증비율. 나머지는 은행이 자기 돈으로 떠안는 몫이에요. "
                      "비율이 내려가면 보증액은 줄고 <b>은행 몫은 늘어나요</b>(심사 강화)."),
    ("비거주 1주택자", "수도권·규제지역 <b>아파트 1채</b>를 타인에게 세 주고, 본인·배우자 모두 그 집에 산 적이 없는 경우. "
                   "2027-01-01부터 전세대출 <b>신규·만기연장이 원칙 금지</b>돼요."),
    ("경과조치 (12월 31일)", "시행 전인 2026-12-31까지 계약금을 냈거나 은행 전산에 접수했으면 종전 기준으로 심사해요. "
                          "<b>상담만 받은 상태는 해당 없음.</b>"),
    ("묵시적 갱신", "계약서 없이 자동으로 연장되는 것. 은행은 <b>새 계약 시작일의 2개월 전</b>을 갱신계약 체결일로 봐요. "
                 "만기 <b>2027-02-27</b>까지 종전 기준, 2-28은 탈락이에요."),
    ("보증과목별 한도", "HF 일반전세자금보증의 최대 보증금액. 무주택 <b>4억</b>, 1주택은 수도권·규제 <b>1.8억</b> / 그 외 <b>2억</b>이에요."),
    ("8/9 인정", "수도권·규제지역은 HF 한도 산출 결과의 <b>8/9만</b> 인정하는 내규. 1.8억 → 1.6억, 2억 → 약 1.78억이에요."),
    ("소요자금별 한도", "임차보증금의 <b>80%</b>에서 기이용 보증잔액을 뺀 금액. 지역과 무관하게 80%예요."),
    ("상환능력별 한도", "연간 인정소득에서 연간 부채상환 예상액을 빼고 우대금액을 더한 금액이에요."),
    ("보증비율 ≠ 한도계수", "보증비율은 한도 산식에 곱하지 않아요. 한도는 <b>세 가지 중 가장 작은 값</b>으로 정해져요."),
    ("DSR", "1년 동안 갚아야 할 모든 대출의 원리금이 연소득에서 차지하는 비율. 은행 <b>40%</b>, 2금융권 <b>50%</b>가 상한이에요."),
    ("DSR 소득산정 예고안", "금감원 2026-12-11 시행세칙 개정 예고안. 상승률 <b>20% 초과 → 2년 평균</b>, "
                         "<b>30% 초과 → 2년·3년 평균 중 작은 값</b>. 2027-01-25 시행 예정이에요."),
    ("전세대출 DSR", "전세대출은 DSR에 <b>원금은 빼고 이자만</b> 반영해요. 1주택자 수도권·규제지역 전세대출은 산입 대상이에요."),
]


def family_bar(indent: str = "    ") -> str:
    rows = [f'{indent}<nav class="pf-family" aria-label="딸깍공방 무료 도구">']
    for key, name, sub, en in TOOLS:
        here = key == HERE
        if here:
            rows.append(f'{indent}  <a class="pf-tool is-here" aria-current="page" href="./" title="{name} — 전세문턱">')
        elif key == "hub":
            rows.append(f'{indent}  <a class="pf-tool" target="_blank" rel="noopener" href="https://pickteller.com/" title="딸깍공방 — pickteller.com">')
        else:
            rows.append(f'{indent}  <a class="pf-tool" target="_blank" rel="noopener" href="https://{sub}.pickteller.com/" title="{name} — {sub}.pickteller.com">')
        rows.append(f'{indent}    <span class="pf-mark" aria-hidden="true">{mark(key, 30, suffix="nav")}</span>')
        rows.append(f'{indent}    <span class="pf-txt"><b>{name}</b><i>{en}</i></span>')
        rows.append(f"{indent}  </a>")
    rows.append(f"{indent}</nav>")
    return "\n".join(rows)


def main() -> int:
    src = (ROOT / "index.src.html").read_text(encoding="utf-8")
    css = (ROOT / "assets" / "app.css").read_text(encoding="utf-8")
    js = (ROOT / "assets" / "app.js").read_text(encoding="utf-8")
    mate = M.guide(MATE_LINE, note=MATE_NOTE, c1="#0E7A63", c2="#3FD3A4", sfx="js") + "\n" + \
        M.words(MATE_WORDS, sfx="js", c1="#0E7A63", lead="어려운 용어 13개를 한 줄로 풀었습니다.")
    out = src
    out = out.replace("__APP_CSS__", css)
    out = out.replace("__PF_MATE_CSS__", M.CSS)
    out = out.replace("__PF_MOTION__", M.MOTION_JS)
    out = out.replace("__APP_JS__", js)
    out = out.replace("<!--PF_MATE-->", '<div class="pf-mate-wrap no-print">\n' + mate + "\n</div>")
    out = out.replace("<!--PF_BRAND_MARK-->", mark("jeonse", 34, suffix="hd"))
    out = out.replace("<!--PF_FAMILY-->", family_bar())
    for ph in ("__APP_CSS__", "__APP_JS__", "<!--PF_MATE-->", "<!--PF_FAMILY-->", "<!--PF_BRAND_MARK-->", "__PF_MATE_CSS__"):
        if ph in out:
            raise SystemExit(f"자리표시자 남음: {ph}")
    (ROOT / "index.html").write_text(out, encoding="utf-8")

    (ROOT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {DOMAIN}sitemap.xml\n", encoding="utf-8")
    today = datetime.date.today().isoformat()
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'  <url>\n    <loc>{DOMAIN}</loc>\n    <lastmod>{today}</lastmod>\n'
        '    <changefreq>weekly</changefreq>\n    <priority>1.0</priority>\n  </url>\n</urlset>\n',
        encoding="utf-8")
    (ROOT / ".nojekyll").write_text("", encoding="utf-8")
    (ROOT / "CNAME").write_text("jeonse.pickteller.com\n", encoding="utf-8")
    print(f"index.html {len(out)/1024:.1f}KB · 패밀리 칩 {len(TOOLS)}개 · 용어 {len(MATE_WORDS)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
