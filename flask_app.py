import os, re, uuid, subprocess, zipfile
from urllib.parse import urlparse
import requests
from flask import Flask, request, send_file

app = Flask(__name__)
BASE = os.path.dirname(os.path.abspath(__file__))
UP = os.path.join(BASE, 'uploads')
OUT = os.path.join(BASE, 'outputs')
os.makedirs(UP, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

VIDEO_EXTS = ('.mp4', '.webm', '.mov', '.mkv', '.m4v', '.avi', '.amv')

PAGE = """<!DOCTYPE html>
<html lang="ko">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>올인원 파일 변환기 + 영상 다운로더</title>
<style>
  body { font-family: sans-serif; background: #f1f5f9; display: flex; justify-content: center; padding: 30px 15px; margin: 0; }
  .box { background: #fff; padding: 25px; border-radius: 14px; width: 100%; max-width: 500px; box-shadow: 0 4px 15px rgba(0,0,0,0.08); }
  h2 { margin: 0 0 15px; text-align: center; }
  label { display: block; font-size: 0.85rem; font-weight: bold; margin: 10px 0 4px; color: #334155; }
  input, select, button { width: 100%; padding: 11px; border-radius: 8px; border: 1px solid #cbd5e1; box-sizing: border-box; font-size: 0.95rem; }
  button { background: #2563eb; color: #fff; border: none; font-weight: bold; cursor: pointer; margin-top: 18px; }
  button:disabled { background: #94a3b8; cursor: wait; }
  .err { background: #fee2e2; color: #b91c1c; padding: 10px; border-radius: 8px; font-size: 0.85rem; margin-bottom: 12px; word-break: break-all; }
  .note { font-size: 0.8rem; color: #64748b; margin-top: 6px; }
  hr { border: none; border-top: 1px solid #e2e8f0; margin: 18px 0 6px; }
</style></head>
<body><div class="box">
  <h2>🔄 올인원 파일 변환기 + 영상 다운로더</h2>
  {ERR}
  <form method="post" enctype="multipart/form-data"
        onsubmit="var b=document.getElementById('btn'); b.disabled=true; b.innerText='처리 중...';">
    <label>🔗 영상 링크 주소 (선택):</label>
    <input type="text" name="url" placeholder="https://... 영상 링크를 붙여넣으세요">
    <div class="note">.mp4 같은 직접 링크와 yt-dlp 지원 사이트를 모두 처리해요. 다운로드가 허용된 영상만 이용하세요.</div>
    <hr>
    <label>파일 선택 (이미지·비디오·사운드·전자책·문서, 선택):</label>
    <input type="file" name="files" multiple>
    <label>🖼️ 이미지 형식:</label>
    <select name="img"><option value="png">PNG</option><option value="jpg">JPG</option><option value="webp">WEBP</option></select>
    <label>🎬 비디오 형식:</label>
    <select name="vid"><option value="amv">AMV</option><option value="mp4">MP4</option><option value="avi">AVI</option></select>
    <label>🎵 사운드 형식:</label>
    <select name="aud"><option value="mp3">MP3</option><option value="wav">WAV</option><option value="ogg">OGG</option></select>
    <label>📚 전자책 형식:</label>
    <select name="ebk"><option value="epub">EPUB</option><option value="mobi">MOBI</option><option value="txt">TXT</option></select>
    <label>📄 문서 형식:</label>
    <select name="doc"><option value="docx">DOCX</option><option value="html">HTML</option><option value="txt">TXT</option></select>
    <button id="btn" type="submit">다운로드 / 변환 시작</button>
  </form>
</div></body></html>"""


def safe_name(text):
    return re.sub(r'[\\/:*?"<>|]', '_', text).strip() or 'video'


def is_direct_video_link(url):
    return urlparse(url).path.lower().endswith(VIDEO_EXTS)


def download_direct(url):
    """직접 영상 파일 링크: requests로 스트리밍 다운로드"""
    ext = os.path.splitext(urlparse(url).path)[1] or '.mp4'
    path = os.path.join(OUT, f"dl_{uuid.uuid4().hex}{ext}")
    with requests.get(url, stream=True, timeout=30) as r:
        r.raise_for_status()
        with open(path, 'wb') as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
    base = safe_name(os.path.splitext(os.path.basename(urlparse(url).path))[0])
    return path, base + ext


def download_ytdlp(url):
    """그 외 사이트: yt-dlp로 mp4 다운로드"""
    import yt_dlp
    name = f"dl_{uuid.uuid4().hex}"
    opts = {
        'outtmpl': os.path.join(OUT, name + '.%(ext)s'),
        'format': 'bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b',
        'merge_output_format': 'mp4',
        'noplaylist': True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = ydl.prepare_filename(info)
        title = safe_name(info.get('title', 'video'))
    mp4_path = os.path.splitext(path)[0] + '.mp4'
    if not path.endswith('.mp4') and os.path.exists(mp4_path):
        path = mp4_path
    return path, title + os.path.splitext(path)[1]


@app.route('/', methods=['GET', 'POST'])
def index():
    err_html = ""
    if request.method == 'POST':
        for d in [UP, OUT]:
            for f in os.listdir(d):
                try: os.remove(os.path.join(d, f))
                except: pass

        files = request.files.getlist('files')[:20]
        url = request.form.get('url', '').strip()
        img_f = request.form.get('img', 'png')
        vid_f = request.form.get('vid', 'amv')
        aud_f = request.form.get('aud', 'mp3')
        ebk_f = request.form.get('ebk', 'epub')
        doc_f = request.form.get('doc', 'docx')
        res_list = []
        logs = []

        # ---- 링크 영상 다운로드 ----
        if url:
            if not url.startswith(('http://', 'https://')):
                logs.append('올바른 링크 주소가 아니에요.')
            else:
                try:
                    if is_direct_video_link(url):
                        res_list.append(download_direct(url))
                    else:
                        res_list.append(download_ytdlp(url))
                except Exception as e:
                    logs.append(f'다운로드 실패: {str(e)[-200:]}')

        # ---- 파일 변환 (기존 기능 그대로) ----
        for i, f in enumerate(files):
            if not f.filename: continue
            orig = os.path.basename(f.filename)
            base, ext = os.path.splitext(orig)
            ext = ext.lower()
            pin = os.path.join(UP, f"in_{i}{ext}")
            f.save(pin)

            if ext in {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif'}:
                pout = os.path.join(OUT, f"out_{i}.{img_f}")
                r = subprocess.run(['ffmpeg', '-y', '-i', pin, pout], capture_output=True, text=True)
                if os.path.exists(pout) and os.path.getsize(pout) > 100: res_list.append((pout, f"{base}.{img_f}"))
                else: logs.append(r.stderr[-200:])

            elif ext in {'.mp4', '.amv', '.avi', '.mov', '.mkv', '.webm'}:
                pout = os.path.join(OUT, f"out_{i}.{vid_f}")
                if vid_f == 'amv':
                    cmds = [
                        ['ffmpeg', '-y', '-i', pin, '-vf', 'scale=160:120,fps=15', '-pix_fmt', 'yuvj420p', '-c:v', 'amv', '-af', 'aresample=22050,aformat=channel_layouts=mono', '-c:a', 'adpcm_ima_amv', '-block_size', '1470', '-strict', '-2', pout],
                        ['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=22050:cl=mono', '-i', pin, '-map', '1:v:0', '-map', '0:a:0', '-shortest', '-vf', 'scale=160:120,fps=15', '-pix_fmt', 'yuvj420p', '-c:v', 'amv', '-c:a', 'adpcm_ima_amv', '-block_size', '1470', '-strict', '-2', pout]
                    ]
                    r = None
                    for c in cmds:
                        r = subprocess.run(c, capture_output=True, text=True)
                        if os.path.exists(pout) and os.path.getsize(pout) > 100: break
                else:
                    r = subprocess.run(['ffmpeg', '-y', '-i', pin, pout], capture_output=True, text=True)
                if os.path.exists(pout) and os.path.getsize(pout) > 100: res_list.append((pout, f"{base}.{vid_f}"))
                else: logs.append(r.stderr[-250:] if r else "변환 실패")

            elif ext in {'.mp3', '.wav', '.ogg', '.m4a', '.flac', '.aac'}:
                pout = os.path.join(OUT, f"out_{i}.{aud_f}")
                r = subprocess.run(['ffmpeg', '-y', '-i', pin, pout], capture_output=True, text=True)
                if os.path.exists(pout) and os.path.getsize(pout) > 100: res_list.append((pout, f"{base}.{aud_f}"))
                else: logs.append(r.stderr[-200:])

            elif ext in {'.epub', '.mobi', '.azw3'}:
                pout = os.path.join(OUT, f"out_{i}.{ebk_f}")
                subprocess.run(['ebook-convert', pin, pout], capture_output=True)
                if not os.path.exists(pout): subprocess.run(['pandoc', pin, '-o', pout], capture_output=True)
                if os.path.exists(pout) and os.path.getsize(pout) > 100: res_list.append((pout, f"{base}.{ebk_f}"))

            elif ext in {'.docx', '.md', '.html', '.htm', '.txt', '.rtf'}:
                pout = os.path.join(OUT, f"out_{i}.{doc_f}")
                subprocess.run(['pandoc', pin, '-o', pout], capture_output=True)
                if os.path.exists(pout) and os.path.getsize(pout) > 100: res_list.append((pout, f"{base}.{doc_f}"))

        # ---- 결과 내려주기 ----
        if len(res_list) == 1:
            return send_file(res_list[0][0], as_attachment=True, download_name=res_list[0][1])
        elif len(res_list) > 1:
            zp = os.path.join(OUT, 'converted.zip')
            with zipfile.ZipFile(zp, 'w') as zf:
                for p, name in res_list: zf.write(p, name)
            return send_file(zp, as_attachment=True, download_name='converted.zip')
        else:
            if not url and not any(f.filename for f in files):
                logs.append('링크를 입력하거나 파일을 선택해 주세요.')
            err_html = f"<div class='err'>오류: {' | '.join(logs)}</div>"

    return PAGE.replace("{ERR}", err_html)


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False)
