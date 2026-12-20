/* 전세문턱 JEONSE THRESHOLD — 2027 전세대출 보증비율·비거주 제한·상품한도·DSR 소득산정 판정기
   기준: 금융위 2026-08-13 「부동산 시장 안정을 위한 금융 종합대책」·행정지도(2027-01-01 시행),
        은행연합회 실무 Q&A 보도(2026-11-30 배포·12-03 보도), 금감원 2026-12-11 시행세칙 개정 예고안(2027-01-25 예정).
   서버 전송 0 · 로그인 0 · 외부 요청은 웹폰트뿐. 체크리스트만 이 브라우저(localStorage)에 저장. */
(function () {
  'use strict';

  /* ── 규정 수치 (2026-12-20 재확인) ───────────────────────────── */
  var D = {
    EFFECTIVE: '2027-01-01',
    DEADLINE: '2026-12-31',
    OLD_START: '2026-08-13',
    LAST_IMPLICIT: '2027-02-27',
    DSR_DATE: '2027-01-25',
    DSR_CUTOFF: '2027-01-24',
    /* 보증비율(%) — 무주택 유지, 1주택만 2027-01-01부터 인하. 다주택은 제한 대상(null) */
    RATIO: {
      '2026': { none: { metro: 80, other: 90 }, one: { metro: 80, other: 90 } },
      '2027': { none: { metro: 80, other: 90 }, one: { metro: 70, other: 80 } }
    },
    /* HF 일반전세자금보증 — 보증과목별 한도(보증금액 기준, 만원) */
    HF_ITEM1: { none: 40000, oneMetro: 18000, oneOther: 20000 },
    HF_FUND: 80,                 /* 소요자금별: 임차보증금 × 80% */
    COMMON_CAP_ONE_METRO: 20000, /* 2025-09-08~ 1주택 수도권·규제 전 기관 공통 대출금액 상한 2억 */
    HUG_ONE_CAP: 20000,          /* HUG: 1주택자 2억 */
    DEPOSIT_CAP: { metro: 70000, other: 50000 }, /* HF 보증대상 임차보증금: 서울·경기·인천 7억 / 그 외 5억 */
    DSR_LOW: 20, DSR_HIGH: 30, DSR_BANK: 40, DSR_NONBANK: 50
  };

  var DEFAULT = {
    houses: 'one', region: 'metro', purpose: 'new',
    htype: 'apt', hregion: 'metro', rent: 'other', live: 'never', exception: 'none',
    deposit: 30000, loan: 24000, used: 0,
    inc2: 5000, inc1: 5000, inc0: 6600, rate: 4.5, dsrcap: 40,
    assessed: 22500, debt: 0, maturity: '2027-02-15'
  };
  var state = clone(DEFAULT);
  var CHECK_KEY = 'jeonse.checks.v1';
  var CHECK_TOTAL = 10;

  var EXC = {
    none:      { n: '예외 없음', nnew: 'no', next: 'no', newTxt: '불가', extTxt: '불가', detail: '예외 사유가 없으면 2027-01-01부터 신규·만기연장이 원칙적으로 금지돼요.', short: '원칙 금지' },
    legal:     { n: '① 법적 의무에 따른 실거주 예정', nnew: 'ok', next: 'ok', newTxt: '가능', extTxt: '가능', detail: '토지거래허가구역에서 세입자 있는 집을 매수한 경우 등. 실거주 의무 시점까지 허용돼요.', short: '신규·연장 가능' },
    inherit:   { n: '② 임대차계약 승계 조건으로 매수', nnew: 'no', next: 'cond', newTxt: '불가', extTxt: '승계 계약 종료일까지', detail: '세입자와의 임대차계약이 끝나지 않아 실거주하지 못하는 경우 — 승계한 임대차계약의 종료일까지만 만기연장이 허용돼요.', short: '연장만 · 승계 종료일까지' },
    deposit:   { n: '③ 임대인의 보증금 미반환', nnew: 'no', next: 'ok', newTxt: '불가', extTxt: '가능', detail: '임대인이 보증금을 돌려주지 않아 전세대출 상환이 어려운 경우 — 만기연장만 허용돼요.', short: '연장만 가능' },
    move:      { n: '④ 퇴거 일정 조정', nnew: 'no', next: 'cond', newTxt: '불가', extTxt: '단기(예: 6개월 내)', detail: '임대차계약 종료로 퇴거할 예정이나 이사 일정 조정이 필요한 경우 — 단기 만기연장(예: 6개월 내)만 허용돼요.', short: '연장만 · 단기' },
    committee: { n: '⑤ 여신심사위원회 불가피성 인정', nnew: 'ok', next: 'ok', newTxt: '가능(심사)', extTxt: '가능(심사)', detail: '비거주 사유의 불가피성이 명백하다고 금융회사 여신심사위원회가 인정하는 경우 — 신규·만기연장 모두 허용돼요. 최종 판단은 은행 몫이에요.', short: '신규·연장 가능(심사)' }
  };

  function $(id) { return document.getElementById(id); }
  function qsa(sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function round1(n) { return Math.round(n * 10) / 10; }
  function pct1(n) { return round1(n).toFixed(1); }
  function num(n) { return Math.round(n).toLocaleString('ko-KR'); }
  function manWon(m) {
    m = Math.round(m);
    if (m === 0) return '0원';
    var sign = m < 0 ? '−' : '';
    m = Math.abs(m);
    var eok = Math.floor(m / 10000), man = m % 10000;
    if (eok > 0 && man > 0) return sign + eok.toLocaleString('ko-KR') + '억 ' + man.toLocaleString('ko-KR') + '만원';
    if (eok > 0) return sign + eok.toLocaleString('ko-KR') + '억원';
    return sign + man.toLocaleString('ko-KR') + '만원';
  }
  function numOr(v, dflt) {
    var n = Number(String(v === undefined || v === null ? '' : v).replace(/[^0-9.\-]/g, ''));
    if (!isFinite(n)) return dflt;
    return n;
  }

  /* ── 계산 엔진 ───────────────────────────────────────────────── */

  function ratioFor(year, houses, region) {
    if (houses === 'many') return null;
    return D.RATIO[String(year)][houses][region];
  }

  function restriction(st) {
    if (st.houses === 'none') {
      return { level: 'none', target: false, reqs: null };
    }
    if (st.houses === 'many') {
      return { level: 'multi', target: true, reqs: null };
    }
    var reqs = [
      { key: 'apt', ok: st.htype === 'apt' && st.hregion === 'metro', label: '수도권·규제지역 아파트 1채 (부부 합산)' },
      { key: 'rent', ok: st.rent === 'other', label: '그 주택을 타인에게 임대 중 (직계존비속 제외)' },
      { key: 'live', ok: st.live === 'never', label: '본인·배우자 모두 실거주 이력 없음' }
    ];
    var target = reqs[0].ok && reqs[1].ok && reqs[2].ok;
    return { level: target ? 'target' : 'no', target: target, reqs: reqs };
  }

  function exceptionOutcome(exc) {
    var e = EXC[exc] || EXC.none;
    return { key: exc in EXC ? exc : 'none', isNew: e.nnew, isExt: e.next, newTxt: e.newTxt, extTxt: e.extTxt, detail: e.detail, name: e.n, short: e.short };
  }
  function isAllowed(exc, purpose) {
    var e = EXC[exc] || EXC.none;
    return purpose === 'new' ? e.nnew : e.next;
  }

  /* HF 일반전세자금보증 — 보증한도 3가지 중 최소값(보증금액 기준) → 8/9 → 대출 가능액 */
  function hfLimit(st) {
    var used = Math.max(0, st.used || 0);
    var deposit = Math.max(0, st.deposit || 0);
    var debt = Math.max(0, st.debt || 0);
    var assessed = Math.max(0, st.assessed || 0);
    var item1;
    if (st.houses === 'none') item1 = Math.max(0, D.HF_ITEM1.none - used);
    else if (st.houses === 'one') item1 = (st.hregion === 'metro' ? D.HF_ITEM1.oneMetro : D.HF_ITEM1.oneOther);
    else item1 = 0; /* 다주택: HF 일반전세자금보증 대상 아님 */
    var item2 = Math.max(0, deposit * D.HF_FUND / 100 - used);
    var item3 = Math.max(0, assessed - debt);
    var rawMin = Math.min(item1, item2, item3);
    var minKey = rawMin === item1 ? 1 : rawMin === item2 ? 2 : 3;
    var metro = st.region === 'metro';
    var adjusted = metro ? Math.floor(rawMin * 8 / 9) : rawMin;
    var ratio = ratioFor(2027, st.houses, st.region);
    var loanByRatio = ratio ? Math.floor(adjusted * 100 / ratio) : 0;
    var cap = (st.houses === 'one' && st.region === 'metro') ? D.COMMON_CAP_ONE_METRO : null;
    var loan = cap !== null ? Math.min(loanByRatio, cap) : loanByRatio;
    var capApplied = cap !== null && loanByRatio > cap;
    var overDeposit = deposit > (metro ? D.DEPOSIT_CAP.metro : D.DEPOSIT_CAP.other);
    return {
      item1: item1, item2: item2, item3: item3, rawMin: rawMin, minKey: minKey,
      metro: metro, adjusted: adjusted, ratio: ratio, loanByRatio: loanByRatio,
      cap: cap, capApplied: capApplied, loan: loan, overDeposit: overDeposit, eligible: st.houses !== 'many'
    };
  }

  /* DSR 소득산정 — 금감원 2026-12-11 시행세칙 개정 예고안 (2027-01-25 시행 예정)
     20% 이하·감소 → 최근 1년 / 20% 초과 → 2년 평균 / 30% 초과 → 2·3년 평균 중 작은 값 */
  function dsrIncome(y2, y1, y0) {
    y2 = Math.max(0, Math.round(numOr(y2, 0)));
    y1 = Math.max(0, Math.round(numOr(y1, 0)));
    y0 = Math.max(0, Math.round(numOr(y0, 0)));
    var growth = null, mode = 'one', recog = y0, avg2 = null, avg3 = null, basis = '최근 1년 소득';
    if (y1 > 0) {
      growth = (y0 - y1) / y1 * 100;
      if (y0 <= y1) { mode = 'one'; recog = y0; basis = '소득 감소 → 최근 1년'; }
      else if ((y0 - y1) * 100 <= D.DSR_LOW * y1) { mode = 'one'; recog = y0; basis = '상승률 20% 이하 → 최근 1년'; }
      else if ((y0 - y1) * 100 <= D.DSR_HIGH * y1) {
        mode = 'two'; avg2 = (y0 + y1) / 2; recog = avg2; basis = '상승률 20% 초과 → 2년 평균';
      } else {
        mode = 'three'; avg2 = (y0 + y1) / 2;
        avg3 = y2 > 0 ? (y0 + y1 + y2) / 3 : avg2;
        recog = Math.min(avg2, avg3);
        basis = '상승률 30% 초과 → 2년·3년 평균 중 작은 값';
      }
    }
    return { y2: y2, y1: y1, y0: y0, growth: growth, mode: mode, recog: recog, avg2: avg2, avg3: avg3, basis: basis, current: y0 };
  }

  function dsrSummary(inc, loan, ratePct, capPct) {
    var interest = Math.max(0, loan) * Math.max(0, ratePct) / 100; /* 연간 이자(만원) */
    var dsr = inc.recog > 0 ? interest / inc.recog * 100 : null;
    var maxInterest = inc.recog * capPct / 100;
    var maxLoan = ratePct > 0 ? maxInterest / (ratePct / 100) : null;
    return {
      interest: interest, dsr: dsr, cap: capPct, maxInterest: maxInterest, maxLoan: maxLoan,
      headroom: maxInterest - interest,
      curDsr: inc.current > 0 ? interest / inc.current * 100 : null
    };
  }

  /* 날짜 — UTC 기준 YYYY-MM-DD */
  function parseISO(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || '');
    if (!m) return null;
    var d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    if (d.getUTCFullYear() !== +m[1] || d.getUTCMonth() !== +m[2] - 1 || d.getUTCDate() !== +m[3]) return null;
    return d;
  }
  function toISO(d) { return d.getUTCFullYear() + '-' + pad2(d.getUTCMonth() + 1) + '-' + pad2(d.getUTCDate()); }
  function addDays(d, n) { return new Date(d.getTime() + n * 86400000); }
  function addMonths(d, n) {
    var y = d.getUTCFullYear(), m = d.getUTCMonth() + n, day = d.getUTCDate();
    var first = new Date(Date.UTC(y, m, 1));
    var last = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate();
    return new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), Math.min(day, last)));
  }
  function todayISO() {
    var d = new Date();
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }
  function dday(today) {
    var t = parseISO(today) || parseISO(todayISO());
    var dl = parseISO(D.DEADLINE), ef = parseISO(D.EFFECTIVE);
    return { days: Math.round((dl - t) / 86400000), toEffective: Math.round((ef - t) / 86400000) };
  }
  /* 계약 만기일 → 묵시적 갱신 판정 */
  function implicitCalc(maturityISO) {
    var mat = parseISO(maturityISO);
    if (!mat) return null;
    var start = addDays(mat, 1);
    var deemed = addMonths(start, -2);
    var deemedISO = toISO(deemed), startISO = toISO(start);
    var ok = deemedISO <= D.DEADLINE;
    var bucket;
    if (maturityISO >= D.OLD_START && maturityISO <= D.DEADLINE) bucket = 'old';
    else if (maturityISO > D.DEADLINE && maturityISO <= D.LAST_IMPLICIT) bucket = 'gap';
    else if (maturityISO > D.LAST_IMPLICIT) bucket = 'new';
    else bucket = 'before';
    return {
      maturity: maturityISO, start: startISO, deemed: deemedISO, ok: ok, bucket: bucket,
      lastMaturity: D.LAST_IMPLICIT, daysToDeadline: Math.round((parseISO(D.DEADLINE) - parseISO(todayISO())) / 86400000)
    };
  }

  /* ── 렌더 ──────────────────────────────────────────────────── */
  function verdictOf(st) {
    var res = restriction(st);
    var r26 = ratioFor(2026, st.houses, st.region);
    var r27 = ratioFor(2027, st.houses, st.region);
    var out = { tone: 'emerald', chip: '', sub: '', alt: '', chips: [] };
    if (st.houses === 'many') {
      out.tone = 'coral';
      out.main = '보증 제한 — <em>다주택</em>';
      out.sub = '<b>다주택자(부부 합산 2주택 이상)</b>는 2027년 이전부터 이미 공적 전세대출 보증 제한 대상이에요(금융위 8·13 대책 현행 유지). 1주택 이하만 HF 일반전세자금보증 대상이에요.';
      out.chips = ['다주택 — 기존 제한 유지', '2026 · 2027 동일'];
      return out;
    }
    if (res.level === 'target') {
      var exc = exceptionOutcome(st.exception);
      var allowed = isAllowed(st.exception, st.purpose);
      var tag = st.purpose === 'new' ? '신규 대출' : (st.purpose === 'implicit' ? '묵시적 갱신(만기연장)' : '만기 연장');
      var excTxt = st.purpose === 'new' ? exc.newTxt : exc.extTxt;
      if (allowed === 'no') {
        out.tone = 'coral';
        if (st.exception === 'none') {
          out.main = '원칙 금지 — <em>예외·경과조치 없음</em>';
          out.sub = '<b>비거주 1주택자 3요건 모두 해당</b> · 예외 사유 없음 → 2027-01-01부터 ' + tag + ' <b>불가</b>. ' +
            '2026-12-31까지 계약금 납부 증명·은행 전산 접수(상담만 불가)면 종전 기준이에요. 묵시적 갱신은 만기 2027-02-27까지.';
        } else {
          out.main = tag + ' <em>불가</em> — 예외는 만기연장만';
          out.sub = '<b>비거주 1주택자 제한 대상</b> · 예외 「' + exc.name + '」는 <b>' + tag + '에는 열리지 않아요</b>(만기연장만 허용). ' +
            '신규까지 가능한 예외는 <b>① 법적 실거주 의무</b>와 <b>⑤ 여신심사위원회 인정</b> 둘뿐이에요.';
        }
      } else if (allowed === 'cond') {
        out.tone = 'warn';
        out.main = tag + ' — <em>조건부 ' + excTxt + '</em>';
        out.sub = '<b>비거주 1주택자 제한 대상</b>이지만 예외 「' + exc.name + '」에 해당해 <b>' + excTxt + '</b> 범위에서 허용돼요. 최종 판단은 은행·보증기관 몫이에요.';
      } else {
        out.tone = 'emerald';
        out.main = tag + ' — <em>예외로 가능</em>';
        out.sub = '<b>비거주 1주택자 제한 대상</b>이지만 예외 「' + exc.name + '」에 해당해 <b>' + excTxt + '</b>. 사유를 증빙해야 하고 최종 판단은 은행 몫이에요.';
      }
      out.chips = ['비거주 1주택 제한 대상', '2027 보증비율 ' + r26 + '% → ' + r27 + '%', exc.short, '12-31 경과조치 확인'];
      return out;
    }
    if (r27 === r26) {
      out.tone = 'emerald';
      out.main = '현행 유지 — 보증비율 <em>' + r27 + '%</em>';
      out.sub = '무주택자는 2027년에도 보증비율이 그대로예요(수도권·규제지역 80% · 그 외 90%). 비거주 1주택자 제한 대상도 아니에요. ';
      out.chips = ['무주택 — 현행 유지', '보증비율 ' + r27 + '%', '제한 대상 아님'];
      return out;
    }
    out.tone = 'warn';
    out.main = '보증비율 <em>' + r26 + '% → ' + r27 + '%</em>';
    out.sub = '1주택자 보증비율이 2027-01-01부터 ' + r26 + '%에서 ' + r27 + '%로 내려가요. 비거주 제한 대상은 아니지만 같은 대출금에서 보증액이 줄고 은행 몫이 늘어나요.';
    out.chips = ['1주택 — 보증비율 인하', r26 + '% → ' + r27 + '%', '제한 대상 아님'];
    return out;
  }

  var lastLimit = null;
  function render() {
    var st = state;
    var loan = Math.max(0, st.loan || 0);
    var deposit = Math.max(0, st.deposit || 0);

    /* 컨트롤 상태 */
    qsa('.opt[data-houses]').forEach(function (b) { onOff(b, b.getAttribute('data-houses') === st.houses); });
    qsa('.opt[data-region]').forEach(function (b) { onOff(b, b.getAttribute('data-region') === st.region); });
    qsa('.opt[data-purpose]').forEach(function (b) { onOff(b, b.getAttribute('data-purpose') === st.purpose); });
    qsa('.opt[data-htype]').forEach(function (b) { onOff(b, b.getAttribute('data-htype') === st.htype); });
    qsa('.opt[data-hregion]').forEach(function (b) { onOff(b, b.getAttribute('data-hregion') === st.hregion); });
    qsa('.opt[data-rent]').forEach(function (b) { onOff(b, b.getAttribute('data-rent') === st.rent); });
    qsa('.opt[data-live]').forEach(function (b) { onOff(b, b.getAttribute('data-live') === st.live); });
    if ($('step-owner')) $('step-owner').hidden = st.houses !== 'one';
    var res = restriction(st);
    if ($('exc-field')) $('exc-field').hidden = !(st.houses === 'one' && res.target);
    if ($('exception')) $('exception').value = st.exception;

    ['deposit', 'loan', 'used', 'inc2', 'inc1', 'inc0', 'rate', 'assessed', 'debt'].forEach(function (id) {
      var el = $(id);
      if (el && document.activeElement !== el) el.value = st[id];
    });
    if ($('dsrcap')) $('dsrcap').value = String(st.dsrcap);
    qsa('.qchip[data-loan]').forEach(function (b) {
      b.setAttribute('aria-pressed', Number(b.getAttribute('data-loan')) === Number(st.loan) ? 'true' : 'false');
    });

    /* ── 히어로 D-day ── */
    var dd = dday(todayISO());
    var ddayTxt = dd.days > 0 ? 'D-' + dd.days : (dd.days === 0 ? 'D-DAY' : '시행 중');
    if ($('hero-dday')) $('hero-dday').textContent = '2026-12-31 마감 ' + ddayTxt;
    if ($('dl-days')) $('dl-days').textContent = ddayTxt;
    if ($('dl-days-label')) $('dl-days-label').textContent = dd.days > 0 ? '2026-12-31 경과조치 마감까지' : (dd.days === 0 ? '오늘이 2026-12-31 마감일' : '2027-01-01 시행일이 지났어요');
    if ($('dl-today')) $('dl-today').textContent = todayISO();

    /* ── DSR ── */
    var inc = dsrIncome(st.inc2, st.inc1, st.inc0);
    var dsr = dsrSummary(inc, loan, Math.max(0, st.rate || 0), Number(st.dsrcap) || D.DSR_BANK);

    /* ── HF 한도 ── */
    var lim = hfLimit(st);
    lastLimit = lim;

    /* ── 결과 상단 verdict ── */
    var v = verdictOf(st);
    if ($('v-kicker')) $('v-kicker').innerHTML = '2027 전세문턱 판정 <i>2027-01-01 시행 · DSR 예고안</i>';
    if ($('v-main')) $('v-main').innerHTML = v.main;
    if ($('v-sub')) $('v-sub').innerHTML = v.sub;
    if ($('v-alt')) $('v-alt').innerHTML = '<b>보증비율</b> ' + (ratioFor(2026, st.houses, st.region) || '제한') + '% → <b>' + (ratioFor(2027, st.houses, st.region) || '제한') + '%</b> · <b>HF 보증한도</b> ' + manWon(lim.adjusted) + ' · <b>DSR(예고안)</b> ' + (dsr.dsr === null ? '—' : pct1(dsr.dsr) + '%');
    if ($('v-chips')) $('v-chips').innerHTML = v.chips.map(function (c) { return '<span class="vchip">' + c + '</span>'; }).join('');

    /* ── KPI ── */
    var r26 = ratioFor(2026, st.houses, st.region), r27 = ratioFor(2027, st.houses, st.region);
    if ($('k-ratio')) {
      if (r27 === null) { $('k-ratio').textContent = '제한'; $('k-ratio-s').textContent = '다주택 — 보증 대상 아님'; }
      else { $('k-ratio').textContent = r27 + '%'; $('k-ratio-s').textContent = (r26 === r27 ? '2026과 동일 · ' : '2026 ' + r26 + '% → ') + (st.region === 'metro' ? '수도권·규제' : '그 외 지역'); }
    }
    var guar26 = r26 ? loan * r26 / 100 : 0, guar27 = r27 ? loan * r27 / 100 : 0;
    if ($('k-guar')) {
      $('k-guar').textContent = r27 ? manWon(guar27) : '—';
      $('k-guar-s').textContent = r27 ? ('대출 ' + manWon(loan) + ' × ' + r27 + '%' + (guar27 !== guar26 ? ' · 2026 대비 ' + manWon(guar27 - guar26) : '')) : '보증 제한 대상';
    }
    if ($('k-bank')) {
      $('k-bank').textContent = r27 ? manWon(loan - guar27) : '—';
      $('k-bank-s').textContent = r27 ? ('은행 자기 몫 ' + (100 - r27) + '%' + ((loan - guar27) !== (loan - guar26) ? ' · 2026 대비 ' + manWon((loan - guar27) - (loan - guar26)) : '')) : '—';
    }
    if ($('k-limit')) {
      $('k-limit').textContent = lim.eligible ? manWon(lim.adjusted) : '—';
      $('k-limit-s').textContent = lim.eligible ? ('3가지 중 최소(' + (lim.minKey === 1 ? '① 보증과목별' : lim.minKey === 2 ? '② 소요자금별' : '③ 상환능력별') + ') · ' + (lim.metro ? '8/9 반영' : '그 외 지역')) : '보증 대상 아님';
    }

    /* ── 카드 ① 보증비율 2026 vs 2027 ── */
    renderRatioCard(st, loan, r26, r27, res);

    /* ── 카드 ② 비거주 1주택자 제한·예외 ── */
    renderRestrictionCard(st, res);

    /* ── 카드 ③ 상품 한도 ── */
    renderLimitCard(st, lim);

    /* ── 카드 ④ DSR ── */
    renderDsrCard(st, inc, dsr, loan);

    /* ── 경과조치 판정기 ── */
    renderMaturity(st.maturity);

    return { inc: inc, dsr: dsr, lim: lim };
  }

  function onOff(b, on) {
    b.classList.toggle('is-on', on);
    if (b.getAttribute('role') === 'radio') b.setAttribute('aria-checked', on ? 'true' : 'false');
    else b.setAttribute('aria-pressed', on ? 'true' : 'false');
  }

  function splitRow(year, ratio, loan, guar, bank, cls) {
    var g = Math.max(0, Math.min(100, ratio));
    return '<div class="ratio-row ' + cls + '">' +
      '<div class="rr-top"><span class="rr-y">' + year + '</span><b class="rr-r">' + ratio + '%</b>' +
      '<span class="rr-l">대출 ' + manWon(loan) + '</span></div>' +
      '<div class="splitbar" role="img" aria-label="' + year + '년 보증기관 ' + ratio + '%, 은행 ' + (100 - ratio) + '%">' +
      '<span class="sb-g" style="width:' + g.toFixed(1) + '%"></span><span class="sb-b" style="width:' + (100 - g).toFixed(1) + '%"></span></div>' +
      '<div class="rr-legend"><span class="lg-g"><i></i>보증기관 몫 <b>' + manWon(guar) + '</b></span>' +
      '<span class="lg-b"><i></i>은행 몫 <b>' + manWon(bank) + '</b></span></div>' +
      '</div>';
  }

  function renderRatioCard(st, loan, r26, r27, res) {
    var box = $('ratio-rows');
    if (!box) return;
    if (r26 === null || r27 === null) {
      box.innerHTML = '<div class="ratio-empty">다주택자는 2026·2027 모두 공적 전세대출 보증 제한 대상이라 보증비율 비교가 의미 없어요.</div>';
    } else {
      var g26 = loan * r26 / 100, g27 = loan * r27 / 100;
      box.innerHTML = splitRow('2026', r26, loan, g26, loan - g26, 'old') + splitRow('2027', r27, loan, g27, loan - g27, 'new');
    }
    var diff = $('ratio-diff');
    if (diff) {
      if (r26 === null || r27 === null) {
        diff.innerHTML = '보증기관(HF·HUG·SGI)의 공적 전세대출 보증 자체가 <b>다주택자에게는 제한</b>돼요.';
      } else if (r26 === r27) {
        diff.innerHTML = '무주택자는 2026·2027 비율이 같아요. 같은 ' + manWon(loan) + ' 대출에서 보증액은 <b>' + manWon(g27) + '</b>, 은행 몫은 <b>' + manWon(loan - g27) + '</b>으로 변함없어요.';
      } else {
        var dg = g27 - g26;
        diff.innerHTML = '같은 ' + manWon(loan) + ' 대출에서 2027년에는 보증액이 <b>' + manWon(dg) + '</b>, 은행 몫이 <b>' + manWon(-dg) + '</b> 늘어나요. 보증비율이 내려가면 은행이 자기 위험으로 떠안는 몫이 커져 <b>심사가 까다로워질 수 있어요</b>.';
      }
    }
    var warn = $('ratio-warn');
    if (warn) {
      if (res.level === 'target' && st.purpose === 'new' && isAllowed(st.exception, 'new') === 'no') {
        warn.hidden = false;
        warn.innerHTML = '<b>⚠ 이 조건은 2027-01-01부터 「비거주 1주택자」 보증 제한 대상이에요.</b> 예외·경과조치에 해당하지 않으면 보증비율과 상관없이 <b>신규 대출 자체가 원칙 금지</b>돼요(카드 ②·경과조치 확인).';
      } else if (res.level === 'target' && st.purpose !== 'new' && isAllowed(st.exception, st.purpose) === 'no') {
        warn.hidden = false;
        warn.innerHTML = '<b>⚠ 이 조건은 2027-01-01부터 「비거주 1주택자」 보증 제한 대상이에요.</b> 예외·경과조치에 해당하지 않으면 <b>만기연장이 원칙 금지</b>돼요(카드 ②·경과조치 확인).';
      } else {
        warn.hidden = true;
        warn.innerHTML = '';
      }
    }
  }

  function renderRestrictionCard(st, res) {
    var badge = $('rest-badge'), reqList = $('req-list'), excOut = $('exc-out'), excNote = $('exc-note'), table = $('exc-table');
    if (!badge) return;
    if (res.level === 'none') {
      badge.className = 'rest-badge ok';
      badge.innerHTML = '해당 없음 — 무주택';
      reqList.innerHTML = '<p class="rest-plain">무주택자는 <b>비거주 1주택자 제한 대상이 아니에요.</b> 보증비율도 2026·2027 같아요(수도권·규제 80% · 그 외 90%).</p>';
      excOut.innerHTML = ''; excOut.hidden = true;
      excNote.hidden = true;
      if (table) table.innerHTML = '';
      return;
    }
    if (res.level === 'multi') {
      badge.className = 'rest-badge no';
      badge.innerHTML = '제한 — 다주택 (기존 규제)';
      reqList.innerHTML = '<p class="rest-plain">다주택자(부부 합산 2주택 이상)는 <b>2027년 이전부터 이미</b> 공적 전세대출 보증 제한 대상이에요. HF 일반전세자금보증도 <b>본인·배우자 합산 1주택 이하</b>만 대상이에요.</p>';
      excOut.innerHTML = ''; excOut.hidden = true;
      excNote.hidden = true;
      if (table) table.innerHTML = '';
      return;
    }
    /* 1주택 */
    var reqs = res.reqs;
    var reqHtml = '<ul class="req-list">' + reqs.map(function (r) {
      return '<li class="' + (r.ok ? 'ok' : 'no') + '"><span class="req-ic" aria-hidden="true">' + (r.ok ? '✓' : '✕') + '</span>' +
        '<span class="req-t">' + r.label + '</span><b class="req-b">' + (r.ok ? '해당' : '아님') + '</b></li>';
    }).join('') + '</ul>';
    reqList.innerHTML = reqHtml;
    if (res.target) {
      badge.className = 'rest-badge no';
      badge.innerHTML = '제한 대상 — 3요건 모두 해당';
    } else {
      badge.className = 'rest-badge ok';
      badge.innerHTML = '해당 없음 — 3요건 중 일부 미충족';
    }
    var ex = exceptionOutcome(st.exception);
    var pTxt = st.purpose === 'new' ? '신규 대출' : (st.purpose === 'implicit' ? '묵시적 갱신 (만기연장)' : '만기 연장');
    var clsNew = (ex.isNew === 'ok' ? 'ok' : ex.isNew === 'cond' ? 'cond' : 'no');
    var clsExt = (ex.isExt === 'ok' ? 'ok' : ex.isExt === 'cond' ? 'cond' : 'no');
    excOut.hidden = false;
    excOut.innerHTML =
      '<div class="eo-head">내 대출 목적: <b>' + pTxt + '</b> · 선택한 예외: <b>' + ex.name + '</b></div>' +
      '<div class="eo-grid">' +
      '<div class="eo-item ' + clsNew + '"><span>신규 대출</span><b>' + ex.newTxt + '</b></div>' +
      '<div class="eo-item ' + clsExt + '"><span>만기 연장</span><b>' + ex.extTxt + '</b></div>' +
      '</div>' +
      '<p class="eo-detail">' + ex.detail + '</p>' +
      '<p class="eo-live"><b>내 목적 판정:</b> ' + (res.target ? (isAllowed(st.exception, st.purpose) === 'no' ? '<span class="bad">불가 — 예외·경과조치 없음</span>' : isAllowed(st.exception, st.purpose) === 'cond' ? '<span class="cond">조건부 가능 — ' + (st.purpose === 'new' ? ex.newTxt : ex.extTxt) + '</span>' : '<span class="good">가능 — ' + (st.purpose === 'new' ? ex.newTxt : ex.extTxt) + '</span>') : '<span class="good">제한 대상 아님 — 일반 기준 적용</span>') + '</p>';
    excNote.hidden = false;
    excNote.innerHTML = res.target
      ? '<b>예외 주택</b>은 계산에서 뺐어요: 매도계약이 체결된 주택, 전용 20㎡ 이하, 상속·경매 등 불가피한 취득, 인구감소지역 주택, 어린이집, 준공 후 미분양 최초 매입, 민간건설임대, 문화재 등(보증기관 내규). 해당되면 보증기관에 증빙 목록을 먼저 물어보세요.'
      : '3요건 중 하나라도 맞지 않으면 이 제한 대상이 아니에요. 예: 직계존비속에게 임대, 아파트가 아닌 주택, 비수도권·비규제지역, 본인·배우자 중 한 명이라도 실거주 이력 있음.';

    if (table) {
      var rows = ['legal', 'inherit', 'deposit', 'move', 'committee'];
      var cell = function (v) {
        return '<td class="' + (v === 'ok' ? 'ok' : v === 'cond' ? 'cond' : 'no') + '">' + (v === 'ok' ? '가능' : v === 'cond' ? '조건부' : '불가') + '</td>';
      };
      table.innerHTML = '<thead><tr><th>예외 사유</th><th>신규</th><th>만기연장</th></tr></thead><tbody>' + rows.map(function (k) {
        var e = EXC[k];
        return '<tr class="' + (st.exception === k ? 'on' : '') + '"><td>' + e.n + '<i>' + e.short + '</i></td>' + cell(e.nnew) + cell(e.next) + '</tr>';
      }).join('') +
        '<tr class="' + (st.exception === 'none' ? 'on' : '') + '"><td>예외 없음<i>원칙 금지</i></td>' + cell('no') + cell('no') + '</tr></tbody>';
    }
  }

  function renderLimitCard(st, lim) {
    var box = $('lim-list');
    if (!box) return;
    if (!lim.eligible) {
      box.innerHTML = '<p class="rest-plain">다주택자는 HF 일반전세자금보증 <b>보증 대상이 아니에요</b>(본인·배우자 합산 1주택 이하 요건).</p>';
      if ($('lim-89')) $('lim-89').innerHTML = '';
      if ($('lim-loan')) $('lim-loan').innerHTML = '';
      if ($('lim-note')) $('lim-note').innerHTML = '보증기관(HF·HUG·SGI) 내규와 상품별 조건은 다를 수 있어요. 실제 가능 여부는 은행·보증기관에 확인하세요.';
      return;
    }
    var n = lim.minKey;
    var row = function (k, title, formula, val) {
      return '<div class="lim-row' + (k === n ? ' is-min' : '') + '">' +
        '<span class="lr-n">' + k + '</span>' +
        '<div class="lr-t"><b>' + title + (k === n ? ' <span class="lr-min">최소</span>' : '') + '</b><i>' + formula + '</i></div>' +
        '<b class="lr-v">' + manWon(val) + '</b></div>';
    };
    var f1, f2, f3;
    if (st.houses === 'none') f1 = '4억 − 기이용 보증잔액 ' + manWon(st.used || 0);
    else if (st.hregion === 'metro') f1 = '1주택 · 수도권·규제 1.8억';
    else f1 = '1주택 · 그 외 지역 2억';
    f2 = '임차보증금 ' + manWon(st.deposit || 0) + ' × 80% − 기이용 ' + manWon(st.used || 0);
    f3 = '연간 인정소득 ' + manWon(st.assessed || 0) + ' − 다른 대출 원리금 ' + manWon(st.debt || 0) + ' (+ 우대 0)';
    box.innerHTML = row(1, '보증과목별 한도', f1, lim.item1) + row(2, '소요자금별 한도', f2, lim.item2) + row(3, '상환능력별 한도', f3, lim.item3);

    $('lim-89').innerHTML = lim.metro
      ? '수도권·규제지역은 HF <b>산출 결과의 8/9만 인정</b> → ' + manWon(lim.rawMin) + ' × 8/9 = <b>' + manWon(lim.adjusted) + '</b> (보증금액 한도)'
      : '그 외 지역은 8/9를 적용하지 않아요 → 보증금액 한도 <b>' + manWon(lim.adjusted) + '</b>';

    var loanHtml = '대출 가능액 ≈ 보증금액 한도 ' + manWon(lim.adjusted) + ' ÷ 2027 보증비율 <b>' + lim.ratio + '%</b> = <b>' + manWon(lim.loanByRatio) + '</b>';
    if (lim.cap !== null) {
      loanHtml += lim.capApplied
        ? ' → 1주택 수도권·규제 <b>전 기관 공통 상한 2억</b> 적용: <b>' + manWon(lim.loan) + '</b>'
        : ' (1주택 수도권·규제 공통 상한 2억 이내)';
    }
    if (st.houses === 'one') loanHtml += ' · HUG 1주택 한도 2억';
    $('lim-loan').innerHTML = loanHtml;

    var notes = '보증비율은 <b>한도 계수가 아니에요</b> — 한도는 ①·②·③ 중 가장 작은 값으로 정해요. ';
    notes += 'HF 일반전세자금보증 기준이며 HUG·SGI·버팀목·특례 상품은 달라요. ';
    if (lim.overDeposit) notes += '<b>⚠ 임차보증금이 HF 보증대상 한도(' + (lim.metro ? '서울·경기·인천 7억' : '그 외 5억') + ')를 넘어요.</b> ';
    notes += '③ 상환능력별 한도의 연간 인정소득은 HF가 자체 기준으로 산정해요 — 입력값은 안내용 예시이고 실제는 보증기관 상담으로 확인하세요.';
    $('lim-note').innerHTML = notes;
  }

  function renderDsrCard(st, inc, dsr, loan) {
    var grid = $('dsr-grid');
    if (!grid) return;
    var growthTxt = inc.growth === null ? '직전 소득 없음' : (inc.growth > 0 ? '+' : '') + pct1(inc.growth) + '%';
    var modeTxt = inc.mode === 'one' ? '최근 1년 소득' : inc.mode === 'two' ? '2년 평균' : '2·3년 평균 중 작은 값';
    var recogWon = manWon(inc.recog);
    var basisDetail = '';
    if (inc.mode === 'two') basisDetail = '2년 평균 ' + manWon(inc.avg2);
    else if (inc.mode === 'three') basisDetail = '2년 평균 ' + manWon(inc.avg2) + ' · 3년 평균 ' + manWon(inc.avg3) + ' 중 작은 값';
    else basisDetail = inc.basis;
    grid.innerHTML =
      '<div class="dsr-box"><span>소득상승률</span><b>' + growthTxt + '</b><i>최근 1년 ' + manWon(inc.y0) + ' vs 직전 ' + manWon(inc.y1) + '</i></div>' +
      '<div class="dsr-box hi"><span>인정 소득 (예고안)</span><b>' + recogWon + '</b><i>' + modeTxt + ' · ' + basisDetail + '</i></div>' +
      '<div class="dsr-box"><span>현재 기준 (근로소득)</span><b>' + manWon(inc.current) + '</b><i>최근 1년 소득 그대로</i></div>' +
      '<div class="dsr-box' + (dsr.dsr !== null && dsr.dsr > dsr.cap ? ' bad' : ' gr') + '"><span>DSR (이자만)</span><b>' + (dsr.dsr === null ? '—' : pct1(dsr.dsr) + '%') + '</b><i>연 이자 ' + manWon(dsr.interest) + ' / 상한 ' + dsr.cap + '%</i></div>';

    var bar = $('dsr-bar');
    if (bar) {
      var d = dsr.dsr === null ? 0 : Math.max(0, Math.min(dsr.dsr, dsr.cap * 1.35));
      var maxScale = Math.max(dsr.cap * 1.25, 50);
      var w = Math.min(100, d / maxScale * 100);
      var capX = dsr.cap / maxScale * 100;
      bar.innerHTML = '<div class="dsr-track" role="img" aria-label="DSR ' + (dsr.dsr === null ? '계산 불가' : pct1(dsr.dsr) + '%, 상한 ' + dsr.cap + '%') + '">' +
        '<span class="dsr-fill' + (dsr.dsr !== null && dsr.dsr > dsr.cap ? ' over' : '') + '" style="width:' + w.toFixed(1) + '%"></span>' +
        '<span class="dsr-cap" style="left:' + capX.toFixed(1) + '%"><i>상한 ' + dsr.cap + '%</i></span></div>' +
        '<div class="dsr-scale"><span>0%</span><span>' + (dsr.dsr === null ? '' : '내 DSR ' + pct1(dsr.dsr) + '% · ') + '이자 상한 ' + manWon(dsr.maxInterest) + '</span></div>';
    }
    var cmp = $('dsr-cmp');
    if (cmp) {
      if (inc.mode === 'one') {
        cmp.innerHTML = '상승률이 20% 이하이거나 소득이 줄면 예고안에서도 <b>최근 1년 소득 그대로</b>예요. 바뀌는 게 없어요.';
      } else {
        var cut = inc.current - inc.recog;
        cmp.innerHTML = '같은 대출이라도 인정 소득이 ' + manWon(inc.current) + ' → <b>' + manWon(inc.recog) + '</b>으로 ' + manWon(cut) + ' 줄어요. ' +
          'DSR ' + dsr.cap + '% 기준 이자 여력은 ' + manWon(inc.current * dsr.cap / 100) + ' → <b>' + manWon(dsr.maxInterest) + '</b>으로 ' + manWon(cut * dsr.cap / 100) + ' 줄어요.';
      }
    }
    var note = $('dsr-note');
    if (note) {
      note.innerHTML = '<b>전세대출 DSR은 원금을 빼고 이자만 반영해요.</b> 1주택자 수도권·규제지역 전세대출은 DSR 산입 대상, 지방·비규제는 미산입(2026-12-10 기준 안내). 갱신으로 만기만 연장하면 DSR을 적용하지 않아요. ' +
        (dsr.dsr !== null && dsr.dsr > dsr.cap ? '<b class="bad">DSR 상한 초과</b> — 대출금·금리를 줄이거나 소득을 더 증빙해야 해요. ' : '') +
        '예고안은 <b>2027-01-24까지</b> 은행 전산 접수·주택 매매계약금 납부·입주자모집공고 사업장 잔금대출이면 종전 기준을 적용해요.';
    }
  }

  function renderMaturity(iso) {
    var out = $('mat-out'), vd = $('mat-verdict');
    if (!out) return;
    var m = implicitCalc(iso);
    if (!m) { out.innerHTML = '<p class="rest-plain">만기일을 YYYY-MM-DD 형식으로 넣어 주세요.</p>'; if (vd) { vd.className = 'mat-verdict'; vd.textContent = ''; } return; }
    var cls, main, sub;
    if (m.bucket === 'old') {
      cls = 'ok'; main = '종전 규정 연장 심사 가능';
      sub = '만기일이 2026-08-13~12-31에 들어와요. 종전 기준으로 연장 심사받아요. <b>대출을 늘리면 증액분은 새 기준</b>이에요.';
    } else if (m.bucket === 'gap' && m.ok) {
      cls = 'ok'; main = '묵시적 갱신이면 종전 기준 가능';
      sub = '새 계약 시작일 ' + m.start + '의 2개월 전 <b>' + m.deemed + '</b>을 갱신계약 체결일로 봐서 2026-12-31 이하예요. 별도 갱신계약서를 12-31까지 쓰면 더 확실해요.';
    } else if (m.bucket === 'new') {
      cls = 'no'; main = '새 기준 적용';
      sub = '간주 체결일이 <b>' + m.deemed + '</b>로 2026-12-31을 넘어요. 묵시적 갱신으로는 종전 기준을 못 받아요. 마지막 만기일은 2027-02-27이에요.';
    } else {
      cls = 'warn'; main = '만기일이 2026-08-13 전이에요';
      sub = '2026-08-13~12-31 만기 도래 건이 아니에요. 계약 만기일을 다시 확인해 주세요.';
    }
    out.innerHTML = '<div class="mat-grid">' +
      '<div class="mat-box"><span>계약 만기일</span><b>' + m.maturity + '</b><i>임대차계약 종료일</i></div>' +
      '<div class="mat-box"><span>새 계약 시작일</span><b>' + m.start + '</b><i>만기 다음 날</i></div>' +
      '<div class="mat-box hi"><span>갱신계약 체결일 (간주)</span><b>' + m.deemed + '</b><i>시작일 2개월 전</i></div>' +
      '<div class="mat-box ' + (m.ok ? 'gr' : 'bad') + '"><span>판정</span><b>' + (m.ok ? '12-31 이하 ✓' : '12-31 초과 ✕') + '</b><i>' + (m.ok ? '묵시적 갱신도 종전 기준' : '묵시적 갱신 불가') + '</i></div>' +
      '</div>';
    if (vd) {
      vd.className = 'mat-verdict ' + cls;
      vd.innerHTML = '<b>' + main + '</b><span>' + sub + '</span>';
    }
    qsa('.qchip[data-mat]').forEach(function (b) { b.setAttribute('aria-pressed', b.getAttribute('data-mat') === iso ? 'true' : 'false'); });
  }

  /* ── 체크리스트 ─────────────────────────────────────────────── */
  function loadChecks() {
    try {
      var raw = localStorage.getItem(CHECK_KEY);
      if (!raw) return [];
      var arr = JSON.parse(raw);
      return Array.isArray(arr) ? arr : [];
    } catch (e) { return []; }
  }
  function saveChecks(arr) {
    try { localStorage.setItem(CHECK_KEY, JSON.stringify(arr)); } catch (e) { /* 저장 불가 환경 */ }
  }
  function renderCheckProgress() {
    var boxes = qsa('.cl-item input[type=checkbox]');
    var n = 0;
    for (var i = 0; i < boxes.length; i++) if (boxes[i].checked) n++;
    if ($('cl-count')) $('cl-count').textContent = n + ' / ' + CHECK_TOTAL + ' 완료';
    if ($('cl-bar-i')) $('cl-bar-i').style.width = (n / CHECK_TOTAL * 100).toFixed(1) + '%';
  }
  function initChecks() {
    var saved = loadChecks();
    var boxes = qsa('.cl-item input[type=checkbox]');
    for (var i = 0; i < boxes.length; i++) {
      boxes[i].checked = !!saved[i];
      boxes[i].addEventListener('change', function () {
        var arr = [];
        var bs = qsa('.cl-item input[type=checkbox]');
        for (var j = 0; j < bs.length; j++) arr[j] = bs[j].checked;
        saveChecks(arr);
        renderCheckProgress();
      });
    }
    if ($('cl-reset')) $('cl-reset').addEventListener('click', function () {
      var bs = qsa('.cl-item input[type=checkbox]');
      for (var j = 0; j < bs.length; j++) bs[j].checked = false;
      saveChecks([]);
      renderCheckProgress();
      toast('체크리스트를 비웠어요');
    });
    renderCheckProgress();
  }

  /* ── URL 해시 ───────────────────────────────────────────────── */
  function encodeState() {
    return 'v=1&h=' + state.houses + '&r=' + state.region + '&p=' + state.purpose +
      '&ht=' + state.htype + '&hr=' + state.hregion + '&rn=' + state.rent + '&lv=' + state.live + '&ex=' + state.exception +
      '&dp=' + state.deposit + '&ln=' + state.loan + '&us=' + state.used +
      '&i2=' + state.inc2 + '&i1=' + state.inc1 + '&i0=' + state.inc0 + '&cr=' + state.dsrcap + '&rt=' + state.rate +
      '&as=' + state.assessed + '&db=' + state.debt + '&mt=' + state.maturity;
  }
  function decodeHash() {
    var h = (location.hash || '').replace(/^#/, '');
    if (!h) return;
    try {
      var p = new URLSearchParams(h);
      var pick = function (v, list) { return list.indexOf(v) >= 0 ? v : null; };
      var v;
      if ((v = pick(p.get('h'), ['none', 'one', 'many']))) state.houses = v;
      if ((v = pick(p.get('r'), ['metro', 'other']))) state.region = v;
      if ((v = pick(p.get('p'), ['new', 'extend', 'implicit']))) state.purpose = v;
      if ((v = pick(p.get('ht'), ['apt', 'other']))) state.htype = v;
      if ((v = pick(p.get('hr'), ['metro', 'other']))) state.hregion = v;
      if ((v = pick(p.get('rn'), ['other', 'family', 'vacant']))) state.rent = v;
      if ((v = pick(p.get('lv'), ['never', 'ever']))) state.live = v;
      if ((v = pick(p.get('ex'), ['none', 'legal', 'inherit', 'deposit', 'move', 'committee']))) state.exception = v;
      ['dp:deposit', 'ln:loan', 'us:used', 'i2:inc2', 'i1:inc1', 'i0:inc0', 'as:assessed', 'db:debt'].forEach(function (pair) {
        var kv = pair.split(':'), n = Number(p.get(kv[0]));
        if (isFinite(n) && n >= 0 && p.get(kv[0]) !== null) state[kv[1]] = n;
      });
      var cr = Number(p.get('cr')); if (cr === 40 || cr === 50) state.dsrcap = cr;
      var rt = Number(p.get('rt')); if (isFinite(rt) && rt >= 0 && rt <= 30) state.rate = rt;
      var mt = p.get('mt'); if (mt && parseISO(mt)) state.maturity = mt;
    } catch (e) { /* 잘못된 해시는 무시 */ }
  }

  /* ── 토스트 ─────────────────────────────────────────────────── */
  var toastTimer = null;
  function toast(msg) {
    var el = $('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove('show'); }, 2400);
  }

  /* ── 이벤트 ─────────────────────────────────────────────────── */
  function bind() {
    var set = function (attr, key, cast) {
      qsa('.opt[data-' + attr + ']').forEach(function (b) {
        b.addEventListener('click', function () { state[key] = cast ? cast(b.getAttribute('data-' + attr)) : b.getAttribute('data-' + attr); if (key === 'houses' && state.houses !== 'one') state.exception = 'none'; if (key === 'purpose' && state.purpose !== 'new' && state.exception === 'none') { /* 유지 */ } render(); });
      });
    };
    set('houses', 'houses'); set('region', 'region'); set('purpose', 'purpose');
    set('htype', 'htype'); set('hregion', 'hregion'); set('rent', 'rent'); set('live', 'live');
    if ($('exception')) $('exception').addEventListener('change', function () { state.exception = this.value; render(); });
    var numBind = function (id, key, lo, hi) {
      var el = $(id); if (!el) return;
      el.addEventListener('input', function () {
        var v = numOr(this.value, state[key]);
        if (lo !== undefined) v = Math.max(lo, v);
        if (hi !== undefined) v = Math.min(hi, v);
        state[key] = v; render();
      });
      el.addEventListener('blur', function () { this.value = state[key]; });
    };
    numBind('deposit', 'deposit', 0, 1000000); numBind('loan', 'loan', 0, 1000000); numBind('used', 'used', 0, 1000000);
    numBind('inc2', 'inc2', 0, 1000000); numBind('inc1', 'inc1', 0, 1000000); numBind('inc0', 'inc0', 0, 1000000);
    numBind('rate', 'rate', 0, 30); numBind('assessed', 'assessed', 0, 1000000); numBind('debt', 'debt', 0, 1000000);
    if ($('dsrcap')) $('dsrcap').addEventListener('change', function () { state.dsrcap = Number(this.value) === 50 ? 50 : 40; render(); });
    qsa('.qchip[data-loan]').forEach(function (b) {
      b.addEventListener('click', function () { state.loan = Number(b.getAttribute('data-loan')); render(); });
    });
    if ($('loan80')) $('loan80').addEventListener('click', function () {
      state.loan = Math.round((state.deposit || 0) * 0.8); render(); toast('희망 전세대출을 보증금의 80%로 맞췄어요');
    });
    if ($('reset')) $('reset').addEventListener('click', function () {
      state = clone(DEFAULT);
      if (history.replaceState) history.replaceState(null, '', location.pathname + location.search);
      render(); toast('예시값으로 되돌렸어요');
    });
    if ($('share-btn')) $('share-btn').addEventListener('click', function () {
      var url = location.origin + location.pathname + '#' + encodeState();
      if (history.replaceState) history.replaceState(null, '', '#' + encodeState());
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url).then(function () { toast('이 조건 링크를 복사했어요'); }, function () { toast('주소창의 링크를 복사해 주세요'); });
      } else { toast('주소창의 링크를 복사해 주세요'); }
    });
    if ($('print-btn')) $('print-btn').addEventListener('click', function () { window.print(); });
    if ($('print-btn2')) $('print-btn2').addEventListener('click', function () { window.print(); });
    if ($('maturity')) $('maturity').addEventListener('input', function () {
      var v = this.value; if (parseISO(v)) { state.maturity = v; renderMaturity(v); }
    });
    if ($('maturity')) $('maturity').addEventListener('change', function () {
      var v = this.value; if (parseISO(v)) { state.maturity = v; renderMaturity(v); } else { this.value = state.maturity; }
    });
    qsa('.qchip[data-mat]').forEach(function (b) {
      b.addEventListener('click', function () {
        state.maturity = b.getAttribute('data-mat');
        if ($('maturity')) $('maturity').value = state.maturity;
        renderMaturity(state.maturity);
      });
    });
    window.addEventListener('hashchange', function () { decodeHash(); render(); });
  }

  function init() {
    decodeHash();
    bind();
    initChecks();
    if ($('print-date')) $('print-date').textContent = new Date().toLocaleDateString('ko-KR', { year: 'numeric', month: 'long', day: 'numeric' });
    if ($('maturity')) $('maturity').value = state.maturity;
    render();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();

  /* 외부 검증용 (읽기 전용) */
  window.JeonseThreshold = {
    D: D,
    ratioFor: ratioFor,
    restriction: restriction,
    exceptionOutcome: exceptionOutcome,
    isAllowed: isAllowed,
    hfLimit: function (s) { return hfLimit(Object.assign({}, state, s || {})); },
    dsrIncome: dsrIncome,
    dsrSummary: dsrSummary,
    implicitCalc: implicitCalc,
    dday: dday,
    todayISO: todayISO,
    state: function () { return clone(state); },
    setState: function (s) { Object.keys(s).forEach(function (k) { state[k] = s[k]; }); return render(); },
    setMaturity: function (iso) { state.maturity = iso; if ($('maturity')) $('maturity').value = iso; renderMaturity(iso); },
    render: render
  };
})();
