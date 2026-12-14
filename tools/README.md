# 자료 추출 도구

통합본 PDF → 앱 자료(`data/blocks.json`, `data/img/*.png`)를 만든다. 내용은 PDF 문구를 그대로 옮기며 새로 쓰지 않는다.

| 단계 | 파일 | 하는 일 |
|---|---|---|
| 1 | `hl.py` | 글자별 형광(노란 바탕) 판별 — 페이지를 그려 글자 뒤 픽셀 색으로 판정 |
| 2 | `parse.py` | 줄 묶기 · 표(선 있는 표) 칸 나누기 |
| 3 | `blocks.py` · `build.py` | 「문제 N…」 단위로 블록 분리, 줄 종류(대·소제목, ㅇ본문, ①번호, 참고·풀이·TIP, 표, 도식 그림) 판별 |
| 4 | `story.py` | 공부 순서판 PDF의 「이해용 해설」 100개 추출 |
| 5 | `make_data.py` | 일정(공부 순서) · 해설 · 블록을 합쳐 `data/blocks.json` 생성 |

```bash
pip install pymupdf
python3 -c "import sys;sys.path.insert(0,'tools');import parse,pickle;d,i=parse.parse('통합본.pdf');[x['row'].__setitem__('lines',None) for x in i if x['kind']=='row'];pickle.dump(i,open('items.pkl','wb'))"
python3 -c "import sys,json;sys.path.insert(0,'tools');import build;json.dump(build.finalize(build.build('통합본.pdf','items.pkl','통합본.txt','img')),open('all.json','w'),ensure_ascii=False)"
python3 tools/story.py 공부순서판.pdf stories.json
python3 tools/make_data.py all.json stories.json data N17,N29   # 마지막 인자를 비우면 100블록 전체
```
`통합본.txt`는 `pdftotext -layout`으로 만든 목차 대조용 텍스트.
