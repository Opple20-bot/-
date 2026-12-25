"""로컬 화면. 실행: streamlit run ui/app.py  (본인 PC에서만 접속하도록 .streamlit/config.toml 에 주소를 고정했다)"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from urbanauto import demo, llm, p1_law, p5_report, project, rules
from urbanauto.config import get_settings
from urbanauto.db import Database
from urbanauto.errors import UrbanAutoError

st.set_page_config(page_title="도시계획 업무 자동화", layout="wide")
S = get_settings()
DB = Database(S.db_path)
LABEL = {"parcel": "토지조서", "landuse": "토지이용계획", "law": "법령·절차", "feasibility": "사업타당성", "report": "보고서"}


def guarded(fn, *a, **k):
    """업무 오류는 고칠 방법을 담은 메시지로, 예상 밖 오류는 로그 안내로 보여준다."""
    try:
        return fn(*a, **k)
    except UrbanAutoError as e:
        st.error(str(e))
    except Exception as e:
        st.error(f"예상하지 못한 오류입니다: {type(e).__name__}. 입력 파일과 함께 로그를 확인하세요.")
        st.exception(e)
    return None


def fmt(m: dict) -> str:
    if m["value"] is None:
        return "산출 불가"
    if m["unit"] == "백만원":
        return f"{m['value'] / 100:,.0f}억원"
    if m["unit"] == "년":
        return f"{m['value']:.0f}년"
    return f"{m['value']:,.{1 if m['unit'] in ('%', '인/ha') else 3 if m['unit'] == '' else 0}f}{m['unit']}"


def cards(metrics: dict, keys: list[str]) -> None:
    for c, k in zip(st.columns(len(keys)), keys):
        if k in metrics:
            c.metric(metrics[k]["label"], fmt(metrics[k]))


def table(rows: list[dict], column_config: dict | None = None) -> None:
    df = pd.DataFrame(rows)
    cfg = {c: st.column_config.NumberColumn(format="localized") for c in df.select_dtypes("number").columns}
    st.dataframe(df, hide_index=True, width="stretch", height=min(35 * (len(df) + 1) + 3, 740),
                 column_config=cfg | (column_config or {}))


# ── 왼쪽: 프로젝트 선택과 실행 ─────────────────────────
with st.sidebar:
    st.subheader("프로젝트")
    plist = DB.projects()
    names = [p["name"] for p in plist]
    name = st.selectbox("작업할 프로젝트", names, index=0 if names else None, placeholder="아직 없음")
    st.divider()
    cfg_path = st.text_input("설정 파일 경로", value=st.session_state.get("cfg", ""), placeholder=r"D:\과업\OO지구\project.yaml")
    steps = st.multiselect("실행할 단계", list(LABEL), list(LABEL), format_func=LABEL.get)
    if st.button("실행", type="primary", width="stretch", disabled=not (cfg_path and steps)):
        with st.spinner("산출 중"):
            res = guarded(lambda: project.execute(project.load(cfg_path), S, steps, log=lambda _: None))
        if res:
            st.session_state["msg"] = f"산출물을 저장했습니다: {res['out']}"
            st.rerun()
    if st.button("가상 자료로 시연", width="stretch"):
        st.session_state["cfg"] = str(demo.create(S.home / "demo"))
        with st.spinner("산출 중"):
            res = guarded(lambda: project.execute(project.load(st.session_state["cfg"]), S, log=lambda _: None))
        if res:
            st.rerun()

if msg := st.session_state.pop("msg", None):
    st.success(msg)
if not name:
    st.title("도시계획 업무 자동화")
    st.write("왼쪽에서 설정 파일을 지정해 실행하거나, '가상 자료로 시연'을 눌러 전체 과정을 확인하세요.")
    st.stop()

pj = next(p for p in plist if p["name"] == name)
pid = pj["id"]
out = S.out_dir(name)
st.title(name)
tabs = st.tabs(["현황", "토지조서", "토지이용계획", "법령·절차", "사업타당성", "보고서", "이력"])
scen = DB.scenarios(pid)
adopted = pj["scenario"] if pj["scenario"] in scen else (scen[0] if scen else None)
pc, fs, lw = DB.latest(pid, "parcel"), DB.latest(pid, "feasibility"), DB.latest(pid, "law")


def download(filename: str) -> None:
    f = out / filename
    if f.is_file():
        st.download_button(f"{filename} 내려받기", f.read_bytes(), filename, key=filename)


with tabs[0]:
    if pc:
        cards(pc["metrics"], ["parcel.area", "parcel.count", "parcel.partial", "parcel.checks"])
    if scen:
        cards(DB.latest(pid, "landuse", adopted)["metrics"], ["landuse.units", "landuse.population", "landuse.density", "landuse.park_ratio"])
    if fs:
        cards(fs["metrics"], ["fs.cost", "fs.npv", "fs.irr", "fs.pi"])
    st.subheader("확인이 필요한 항목")
    todo = []
    for n in scen:
        r = DB.latest(pid, "landuse", n)
        todo += [{"구분": f"토지이용계획 {n}", "항목": c["항목"], "판정": c["판정"], "내용": f"{c['계획']} / {c['기준']}"}
                 for c in r["tables"]["checks"] if c["판정"] != "적합"]
    if pc:
        todo += [{"구분": "토지조서", "항목": c["구분"], "판정": "확인필요", "내용": f"{c.get('PNU', '')} {c['내용']}"} for c in pc["tables"]["checks"]]
    if lw:
        todo += [{"구분": "이행절차", "항목": c["절차"], "판정": c["판정"], "내용": f"{c['시기']} · {c['근거']}"}
                 for c in lw["tables"]["screening"] if c["판정"] in ("대상", "근접", "검토필요")]
    if todo:
        table(todo)
    else:
        st.write("없음")

with tabs[1]:
    if not pc:
        st.info("토지조서를 실행하면 결과가 표시됩니다.")
    else:
        a, b = st.columns(2)
        pct = {"비율": st.column_config.NumberColumn("구성비", format="percent"), "면적": st.column_config.NumberColumn("면적(㎡)", format="localized"),
               "jimok": "지목", "owner_type": "소유구분"}
        for k in ("jimok", "zones"):
            for r in pc["tables"][k]:
                r["면적"] = round(r["면적"])
        with a:
            st.subheader("지목별")
            table(pc["tables"]["jimok"], column_config=pct)
        with b:
            st.subheader("용도지역별")
            table(pc["tables"]["zones"], column_config=pct)
        if pc["tables"]["checks"]:
            st.subheader("확인 필요")
            table(pc["tables"]["checks"])
        download("2_토지조서.xlsx")
        download("2_편입필지.gpkg")
        download("2_편입필지.dxf")

with tabs[2]:
    if not scen:
        st.info("토지이용계획을 실행하면 대안이 표시됩니다.")
    else:
        pick = st.radio("대안", scen, index=scen.index(adopted), horizontal=True, format_func=lambda n: f"{n} (채택)" if n == adopted else n)
        r = DB.latest(pid, "landuse", pick)
        cards(r["metrics"], ["landuse.units", "landuse.population", "landuse.density", "landuse.gfa", "landuse.park_ratio"])
        table([{"용지": x["name"], "용도지역": x.get("zone", ""), "면적(㎡)": round(x["area"], 1), "구성비": x["ratio"],
                "용적률(%)": x.get("far"), "세대수": x["units"], "인구": round(x["population"])} for x in r["tables"]["rows"]],
              column_config={"구성비": st.column_config.NumberColumn(format="percent")})
        st.subheader("법정 기준 검토")
        table(r["tables"]["checks"])
        download("3_토지이용계획.xlsx")

with tabs[3]:
    st.subheader("규모별 이행절차")
    c1, c2, c3 = st.columns(3)
    kind = c1.selectbox("사업 유형", rules.KINDS, index=rules.KINDS.index(pj["kind"]) if pj["kind"] in rules.KINDS else 0)
    base = DB.latest(pid, "landuse", adopted)["metrics"] if scen else {}
    area = c2.number_input("사업면적(㎡)", 1.0, value=float(base["landuse.area"]["value"]) if base else 100000.0, step=1000.0)
    units = c3.number_input("세대수", 0, value=int(base["landuse.units"]["value"]) if base else 0, step=50)
    res = guarded(rules.screen, kind, area, units)
    if res:
        table(res)
    st.caption(f"전국 공통 법령 기준({rules.load()['checked_on']} 대조). 조례와 개별 협의 결과가 우선한다.")
    st.subheader("법령 인용 확인")
    txt = st.text_area("보고서 문장", placeholder="「도시개발법 시행령」 제2조제1항에 따라 …")
    if txt:
        found = p1_law.check_citations(DB, txt)
        if found:
            table(found)
        else:
            st.write("「법령명」 제N조 형식의 인용이 없습니다.")
    st.subheader("저장된 법령")
    laws = p1_law.laws(DB)
    if laws:
        table(laws, column_config={"name": "법령", "versions": "저장된 판", "effective": "최신 시행일", "fetched_at": "저장 시각"})
        sel = st.selectbox("개정 비교할 법령", [x["name"] for x in laws if x["versions"] > 1], index=None, placeholder="두 판 이상 저장된 법령")
        if sel:
            v = p1_law.law_versions(DB, sel)
            table(p1_law.diff_versions(DB, v[1]["id"], v[0]["id"]))
    download("1_법령검토서.xlsx")

with tabs[4]:
    if not fs:
        st.info("사업타당성을 실행하면 결과가 표시됩니다.")
    else:
        cards(fs["metrics"], ["fs.revenue", "fs.cost", "fs.profit", "fs.peak"])
        cards(fs["metrics"], ["fs.npv", "fs.irr", "fs.pi", "fs.breakeven"])
        st.caption(fs["metrics"]["fs.npv"]["source"] + " · 세전, VAT·금융비용 제외. 경제성 B/C와 다른 지표다.")
        fl = pd.DataFrame(fs["tables"]["flow"])
        st.subheader("연차별 현금흐름 (억원)")
        st.bar_chart(pd.DataFrame({"연도": fl["year"].astype(str), "수입": fl["rev"] / 100, "비용": -fl["cost"] / 100}),
                     x="연도", y=["수입", "비용"], color=["#1F3A5F", "#C77D2B"], y_label="", x_label="")
        st.subheader("NPV 민감도 (억원)")
        sv = pd.DataFrame(fs["tables"]["sensitivity"])
        sv = sv.set_index("비용 변동").rename(columns=lambda c: f"수입 {c}")
        sv.index = sv.index.map("비용 {:+.0%}".format)
        table((sv / 100).round().astype(int).reset_index(names="구분").to_dict("records"))
        download("4_사업타당성.xlsx")

with tabs[5]:
    metrics = p5_report.collect_metrics(DB, pid, adopted)
    st.subheader("1. ChatGPT 요청문")
    task = st.text_input("작성할 내용", "검토 결과를 5개 항목으로 요약하라.")
    st.code(llm.make_prompt(metrics, task), language=None, wrap_lines=True)
    st.caption("집계 수치만 포함한다. 지번·소유 정보는 넣지 않는다. 외부 전송 가능 여부는 과업 보안 기준을 따른다.")
    if S.openai_key and S.llm_model and st.button("OpenAI API로 작성"):
        r = guarded(llm.generate, S, metrics, task)
        if r:
            st.session_state["draft"] = r["text"]
    st.subheader("2. 문안 수치 확인")
    draft = st.text_area("문안", key="draft", height=180, placeholder="ChatGPT가 쓴 문안을 붙여넣으면 산출값과 다른 수치를 찾는다.")
    bad = llm.check_numbers(draft, metrics) if draft else []
    if draft:
        if bad:
            st.warning(f"산출값과 일치하지 않는 수치 {len(bad)}건. 고치기 전에는 PPT를 만들 수 없습니다.")
            table(bad)
        else:
            st.success("모든 수치가 산출값과 일치합니다.")
    st.subheader("3. PPT 생성")
    tpl = st.file_uploader("회사 PPT 양식(선택)", type="pptx")
    if st.button("PPT 만들기", type="primary", disabled=bool(bad)):
        with tempfile.TemporaryDirectory() as td:
            t = None
            if tpl:
                t = Path(td) / "template.pptx"
                t.write_bytes(tpl.getvalue())
            r = guarded(p5_report.run, DB, pid, name, out, adopted, t, draft)
        if r:
            for w in r["warnings"]:
                st.warning(w)
            st.success(f"{r['slides']}장을 만들었습니다.")
    download("5_검토보고서.pptx")

with tabs[6]:
    table([{**r, "program": LABEL.get(r["program"], r["program"])} for r in DB.runs(pid)],
          column_config={"id": "번호", "program": "단계", "scenario": "대안", "status": "결과", "message": "오류 내용",
                         "created_at": "실행 시각", "input_hash": "입력 파일 해시"})
