# 상위계획·관련계획 수집·검토 프로그램 (planreview)

대상지를 넣으면 검토해야 할 상위·관련계획을 찾아 주고, 원문(PDF·HWP·HWPX)을 보존·추출한 뒤 상충 후보를 근거 쪽과 함께 정리한다.

- [수집경로 조사](docs/01_수집경로_조사.md): 제공기관, 자동·반자동·수동 구분
- [DB·위계·검색 설계](docs/02_DB_위계_검색_설계.md): 테이블, 근거 조문, 검색 방식

## 설치

Python 3.11 이상이 필요하다.

- 윈도우: `setup.bat`을 한 번 실행한 뒤 `planreview.cmd`를 연다. (윈도우 실기 시험은 하지 못했다. 막히면 아래 명령을 직접 쓴다)
- 공통: `pip install -r requirements.txt` 후 이 폴더에서 `python -m planreview …`

자료는 `plan-data/`에 쌓인다. 원본은 `plan-data/originals/`, 대장은 `plan-data/plans.db`, 결과는 `plan-data/보고서/`에 있다. 이 폴더는 Git에 올라가지 않는다.

## 사용 순서

```bash
# 1. 토지이음 전국 도시·군기본계획 목록 갱신 (20여 쪽, 처음 한 번)
planreview collect-eum --index

# 2. 대상지로 관련 계획 찾기. 없는 계획은 검색어와 수집처를 보고서 2장에 적어 준다
planreview site "박람회장" "전남 여수시 덕충동" -k 박람회장 -k 덕충동

# 3. 원문 모으기
planreview collect-eum --project 박람회장                       # 토지이음에 있는 것
planreview collect-url "https://….pdf" --title "계획명"          # 파일 주소를 아는 것
planreview add 받은파일.hwp --title "계획명" --url "게시글 주소"    # 직접 받은 것

# 4. 고시번호·승인일 등 확인한 정보 적기 (번호는 list로 확인)
planreview set 12 --status 확정 --status-basis "여수시 고시 제○호" --established-on 2020-01-01

# 5. 추출 → 분석 → 보고서
planreview extract            # 스캔본이 있으면 --ocr
planreview analyze 박람회장
planreview report 박람회장     # 검토서(MD)와 검토대장(XLSX)
planreview verify             # 원본이 받은 그대로인지 확인
```

`site`를 같은 이름으로 다시 실행하면 새로 등록한 계획까지 연결된다. `decide 번호 "의견"`으로 검토항목에 판단을 남기면 다시 분석해도 지워지지 않는다.

고시목록은 [공공데이터포털](https://www.data.go.kr/data/15083101/fileData.do)에서 CSV를 받아 `gosi import 파일.csv`로 넣고 `gosi search 여수 박람회`로 찾는다.

## AI 분석 (선택)

규칙 분석은 지표·공간구조·문장 찾기까지다. 서술문의 방향 차이와 시사점은 AI가 필요하다.

| 방법 | 명령 | 비용 |
|---|---|---|
| Claude API | `ai estimate 용역` → `ai run 용역 --max-usd 5` | 사용량만큼. 한도에 닿기 전에 멈춘다 |
| 구독 중인 AI에 붙여 넣기 | `ai export 용역` → 답변 JSON 저장 → `ai import 용역 답변.json --doc 문서번호` | 추가 비용 없음 |

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

두 방법 모두 원문에 없는 인용문은 저장하지 않는다. API를 쓰면 원문 텍스트가 외부로 전송되므로 비공개 자료는 발주처 보안 기준을 먼저 확인한다. 기본 모델은 30일 데이터 보관이 필요하며, 요청이 거절되면 다른 Claude 모델로 자동 전환되도록 설정돼 있다. 모델은 환경변수 `PLANREVIEW_MODEL`로 바꾼다.

## 법제처 연계 (선택)

[법제처 공동활용](https://open.law.go.kr)에서 받은 신청 ID를 환경변수 `LAW_OC`에 넣고 `collect-law "도시·군기본계획수립지침"`을 실행한다.

## OCR 설치 (스캔본이 있을 때)

Tesseract와 한국어 데이터가 필요하다. 윈도우는 [UB Mannheim 설치판](https://github.com/UB-Mannheim/tesseract/wiki)에서 Korean을 선택하고 설치 폴더를 PATH에 넣는다. 우분투는 `apt install tesseract-ocr tesseract-ocr-kor`.

## 한계

- 상충 항목은 **검토 후보**다. 인용 전에 원문 해당 쪽을 확인한다. 'PDF 85쪽'은 파일 순번이며 인쇄된 쪽번호와 다를 수 있다.
- 그림·도면 속 내용(공간구조도, 용도지역도)은 읽지 못한다. 글자 추출이 안 된 쪽은 '확인 필요'로 표시된다.
- 규칙 분석은 '기정', '상위 및 관련계획 검토', '대안' 같은 제목 아래의 내용을 다른 계획의 내용으로 보고 비교에서 뺀다. 제목 형식이 다른 보고서에서는 섞일 수 있다.
- PDF 표는 칸 경계가 사라져 숫자와 항목이 어긋날 수 있다.
- 법령 조문은 2026-12-26 기준이다. 탄소중립기본법·지방분권균형발전법·산업입지법 등은 시행예정 개정이 있으므로 인용 전에 다시 확인한다.
- `robots.txt`와 로그인·차단을 우회하지 않는다.

## 자료 출처

- `planreview/data/regions.csv`: 본 데이터는 통계청 통계지리정보서비스(SGIS, https://sgis.kostat.go.kr)에서 공공누리 제1유형으로 개방한 행정동 경계를 가공한 것이며(가공: vuski/admdongkor, https://github.com/vuski/admdongkor), CC BY 4.0으로 배포됩니다.
- `tests/fixtures/`: 시험용으로 만든 합성문서이며 실제 계획이 아니다.
