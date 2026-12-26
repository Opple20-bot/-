"""회의 녹음을 이 PC 안에서 글로 바꾼다. 음성은 밖으로 나가지 않는다.

  python transcribe.py setup                모델 내려받기(최초 1회, 약 0.8GB)
  python transcribe.py 회의.m4a             → 회의_전사.txt
  python transcribe.py watch 녹음폴더       새 녹음이 생기면 계속 처리
"""
import argparse, os, re, sys, tarfile, time, urllib.request
from pathlib import Path

BASE = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/'
HOME = Path(os.environ.get('YONGYEOK_MODELS', Path.home() / '.yongyeok-models'))
W = 'sherpa-onnx-whisper-turbo'
V = 'sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17'
SEG = 'sherpa-onnx-pyannote-segmentation-3-0'
EMB = '3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx'
FILES = [f'asr-models/{W}.tar.bz2', f'asr-models/{V}.tar.bz2', f'speaker-segmentation-models/{SEG}.tar.bz2',
         f'speaker-recongition-models/{EMB}']
AUDIO = {'.m4a', '.mp3', '.wav', '.aac', '.ogg', '.flac', '.wma', '.mp4', '.3gp', '.amr'}
RATE = 16000


def setup():
    HOME.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        name = f.split('/')[-1]
        if (HOME / name.replace('.tar.bz2', '')).exists():
            continue
        print('내려받는 중:', name, flush=True)
        part = HOME / (name + '.part')
        urllib.request.urlretrieve(BASE + f, part)
        if name.endswith('.tar.bz2'):
            with tarfile.open(part) as t:
                t.extractall(HOME, filter='data')
            part.unlink()
        else:
            part.rename(HOME / name)
    print('준비가 끝났습니다.')


def load(path):
    import av
    import numpy as np
    out = []
    with av.open(str(path)) as c:
        r = av.AudioResampler(format='flt', layout='mono', rate=RATE)
        for frame in c.decode(audio=0):
            out += [x.to_ndarray().ravel() for x in r.resample(frame)]
        out += [x.to_ndarray().ravel() for x in r.resample(None)]
    return np.concatenate(out).astype('float32')


def speakers(audio, count):
    import sherpa_onnx as so
    cfg = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(HOME / SEG / 'model.onnx')), num_threads=4),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(HOME / EMB), num_threads=4),
        clustering=so.FastClusteringConfig(num_clusters=count or -1, threshold=0.6),
        min_duration_on=0.3, min_duration_off=0.5)
    return [(s.start, s.end, s.speaker) for s in so.OfflineSpeakerDiarization(cfg).process(audio).sort_by_start_time()]


def merge(segs, gap=1.0, limit=25.0):
    """같은 사람이 이어 말한 구간을 묶고, 인식 한도(30초)를 넘지 않게 나눈다."""
    out = []
    for b, e, w in segs:
        if out and out[-1][2] == w and b - out[-1][1] <= gap and e - out[-1][0] <= limit:
            out[-1][1] = max(e, out[-1][1])
            continue
        while e - b > limit:
            out.append([b, b + limit, w])
            b += limit
        out.append([b, e, w])
    return out


UNIT = {'만': 10**4, '억': 10**8, '조': 10**12}


def numbers(text):
    """'4만 8천', '48,000'을 같은 값으로 읽어 숫자 목록을 만든다."""
    t = re.sub(r'(?<=\d)[, ](?=\d{3}(?!\d))', '', text)
    t = re.sub(r'(\d)\s+(?=[천만억조])', r'\1', t)
    t = re.sub(r'([만억조])\s+(?=\d)', r'\1', t)
    found = []
    for m in re.finditer(r'(?:\d+(?:\.\d+)?[천만억조]*)+', t):
        total = part = 0.0
        for n, u in re.findall(r'(\d+(?:\.\d+)?)([천만억조]*)', m[0]):
            x = float(n)
            for c in u:
                if c == '천':
                    x *= 1000
                else:
                    total += (part + x) * UNIT[c]
                    part = x = 0
            part += x
        found.append(total + part)
    return sorted(x for x in found if x >= 10)      # '두 개'와 '2개'처럼 표기만 다른 작은 수는 뺀다


def recognizers():
    import sherpa_onnx as so
    w, v = HOME / W / 'turbo-', HOME / V
    n = max(2, min(8, os.cpu_count() or 4))
    main = so.OfflineRecognizer.from_whisper(f'{w}encoder.int8.onnx', f'{w}decoder.int8.onnx', f'{w}tokens.txt',
                                             language='ko', num_threads=n)
    check = so.OfflineRecognizer.from_sense_voice(str(v / 'model.int8.onnx'), str(v / 'tokens.txt'),
                                                  language='ko', use_itn=True, num_threads=n)
    return main, check


def read(rec, clip):
    s = rec.create_stream()
    s.accept_waveform(RATE, clip)
    rec.decode_stream(s)
    return re.sub(r'<\|[^>]*\|>', '', s.result.text).strip()


def stamp(sec):
    return f'{int(sec) // 3600:d}:{int(sec) // 60 % 60:02d}:{int(sec) % 60:02d}'


def convert(path, count=0, recs=None):
    path = Path(path)
    began = time.time()
    audio = load(path)
    main, check = recs or recognizers()
    lines, doubts = [], 0
    for b, e, w in merge(speakers(audio, count)):
        clip = audio[max(0, int((b - .15) * RATE)):int((e + .25) * RATE)]
        text = read(main, clip)
        if not text:
            continue
        other = read(check, clip)
        note = ''
        if numbers(text) != numbers(other):
            doubts += 1
            note = f'  [숫자확인: 다른 인식 결과 "{other}"]'
        lines.append(f'[{stamp(b)}] 화자{w + 1}: {text}{note}')
    out = path.with_name(path.stem + '_전사.txt')
    head = [f'녹음 파일: {path.name}', f'길이: {stamp(len(audio) / RATE)}',
            f'숫자 확인이 필요한 곳: {doubts}곳', '화자 번호는 목소리로 나눈 것이며 이름은 확인이 필요하다.', '']
    tmp = out.with_suffix('.tmp')
    tmp.write_text('\n'.join(head + lines) + '\n', encoding='utf-8')
    tmp.replace(out)
    print(f'{out}  (음성 {len(audio) / RATE:.0f}초, 처리 {time.time() - began:.0f}초, 숫자 확인 {doubts}곳)', flush=True)
    return out


def watch(folder, count):
    folder, recs, sizes, failed = Path(folder), None, {}, set()
    print('새 녹음을 기다립니다:', folder, flush=True)
    while True:
        for p in sorted(folder.iterdir()):
            if p.suffix.lower() not in AUDIO or p in failed or p.with_name(p.stem + '_전사.txt').exists():
                continue
            size = p.stat().st_size
            if sizes.get(p) != size or not size:      # 복사가 끝날 때까지 기다린다
                sizes[p] = size
                continue
            try:
                recs = recs or recognizers()
                convert(p, count, recs)
            except Exception as err:
                failed.add(p)
                print(f'처리하지 못했습니다: {p.name} ({err})', flush=True)
        time.sleep(10)


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('what')
    a.add_argument('folder', nargs='?')
    a.add_argument('--speakers', type=int, default=0, help='참석자 수를 알면 적는다')
    x = a.parse_args()
    if x.what == 'setup':
        setup()
    elif x.what == 'watch':
        watch(x.folder or '.', x.speakers)
    else:
        convert(x.what, x.speakers)
