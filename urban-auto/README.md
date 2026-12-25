# urbanauto: 도시계획 업무 통합 자동화

구역계·지적도·단가를 한 번 입력하면 토지조서, 토지이용계획표, 법령검토서, 사업타당성 엑셀과 PPT 보고자료를 같은 수치로 만든다.
설계 내용과 한계는 [docs/설계서.md](docs/설계서.md)에 있다.

## 설치 (Windows, Python 3.11 이상)

```bat
cd urban-auto
py -m venv .venv
.venv\Scripts\activate
pip install -e ".[ui,llm,dev]"
urbanauto demo
streamlit run ui/app.py
```

`urbanauto demo`는 가상 자료로 전 과정을 실행한다. 결과는 `workspace\output`에 저장된다.

## 실제 과업에 쓰기

1. `workspace\demo` 폴더를 복사해 과업 폴더를 만든다.
2. 구역계 DXF, 지적도 SHP, 대장 CSV(`PNU` 열 필수)를 넣는다. DWG는 AutoCAD에서 DXF로 저장한다.
3. `project.yaml`을 고친다.
4. `urbanauto run D:\과업\project.yaml`을 실행한다. 일부만 다시 하려면 `--steps landuse,feasibility,report`를 붙인다.

| `project.yaml` 항목 | 내용 |
|---|---|
| `kind` | `도시개발`, `정비`, `산업단지` 중 하나 |
| `scenario` | 채택 대안. 법령·사업성·보고서가 이 대안을 쓴다 |
| `parcel.epsg` | 면적 계산 좌표계(m 단위). 중부원점은 5186 |
| `parcel.boundary_layer` | 구역계가 있는 CAD 레이어 |
| `parcel.columns` | 필드명이 다를 때 지정. 예: `{pnu: A1, official_area: A5}` |
| `landuse.dxf.layers` | CAD 레이어와 용지 이름의 연결 |
| `landuse.scenarios` | 대안별 용지 속성. `far`는 %, `gfa_per_unit`은 세대당 연면적(㎡) |
| `feasibility` | `unit_price`는 원/㎡, `amount`는 백만원, `discount_rate`는 소수(0.045 = 4.5%) |
| `schedule` | 연도별 비율. 합계가 1이어야 한다 |
| `report.template` | 회사 PPT 양식 경로(선택) |

## 명령

| 명령 | 기능 |
|---|---|
| `urbanauto law-sync 도시개발법` | 법령을 저장하고 개정 확인(법제처 키 필요) |
| `urbanauto cite 보고서.txt` | 법령 인용이 저장된 조문에 있는지 확인 |
| `urbanauto prompt "과업명"` | ChatGPT에 붙여넣을 요청문 출력 |
| `urbanauto check-text "과업명" 문안.txt` | 문안의 수치를 산출값과 대조 |
| `urbanauto check-api` | 발급받은 키로 공공 API 연결 확인 |

API를 쓰려면 `.env.example`을 `.env`로 복사해 키를 넣는다. 키가 없어도 파일 입력 기능은 모두 동작한다.
공공 API와 OpenAI API는 실제 서버로 시험하지 않았으므로 `check-api`를 먼저 실행한다.

## QGIS에서 쓰기

공간처리 툴박스 → Python 아이콘 → '툴박스에 스크립트 추가'에서 `qgis/urbanauto_overlay.py`를 고른다. '편입필지 면적 산정' 도구가 생긴다.

## 시험

```bat
pytest
```
