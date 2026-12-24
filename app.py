"""Local web server for 农房平面图转效果图 (farmhouse-plan-to-render).

Run:
    python app.py --open
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import time
import webbrowser
from pathlib import Path
from time import monotonic, sleep
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'vendor'))
sys.path.insert(0, str(ROOT / 'src'))

from flask import Flask, jsonify, redirect, request, send_file, send_from_directory
from werkzeug.serving import make_server

from config import APP_NAME, APP_VERSION, load_config
import render_service

WEB_DIR = ROOT / 'web'
SAMPLE_PLAN = ROOT / 'samples' / 'sample-plan.pdf'
DATA_DIR = ROOT / 'data'
RENDER_DIR = ROOT / 'output' / 'renders'

try:
    SETTINGS = load_config()
except ValueError as _config_error:
    print(f'配置错误：{_config_error}', file=sys.stderr)
    raise SystemExit(2)
render_service.configure_blender(SETTINGS.get('blender_exe'))

app = Flask(__name__, static_folder=str(WEB_DIR), static_url_path='')
app.config.update(MAX_CONTENT_LENGTH=int(SETTINGS['max_upload_mb']) * 1024 * 1024)

LOCAL_HOST = re.compile(r'(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?', re.IGNORECASE)
RENDER_JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()


@app.before_request
def local_only():
    """Refuse cross-site calls unless the user explicitly allows remote access."""
    if SETTINGS['allow_remote'] or SETTINGS.get('_effective_allow_remote'):
        return None
    host = request.environ.get('HTTP_HOST', '')
    if not LOCAL_HOST.fullmatch(host):
        return jsonify(error='仅接受本机地址访问。需要局域网共享时请设置 allow_remote=true。'), 400
    origin = request.headers.get('Origin')
    if origin and origin != request.host_url.rstrip('/'):
        return jsonify(error='请从本工具自身的页面调用接口。'), 403
    return None


@app.after_request
def secure_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Cache-Control'] = 'no-store' if request.path.startswith('/api/') else 'no-cache'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; img-src 'self' data: blob:; "
        "script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; worker-src 'self' blob:; frame-src 'self' blob:; object-src 'none'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    return response


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error=f'文件超过 {SETTINGS["max_upload_mb"]} MiB 上限，请压缩后重试。'), 413


@app.get('/')
def home():
    return send_from_directory(WEB_DIR, 'index.html')


@app.get('/favicon.ico')
def favicon_ico():
    return '', 204


@app.get('/api/health')
def health():
    return jsonify(
        service=APP_NAME,
        version=APP_VERSION,
        features=['plan-pdf-to-render', 'model-geometry', 'blender-addon'],
        blender=render_service.blender_status(),
        styles=[{'key': key, 'label': value['label'], 'wall': value['wall'], 'roof': value['roof']}
                for key, value in render_service.STYLES.items()],
        views=[{'key': key, 'label': value['label']} for key, value in render_service.VIEWS.items()],
        qualities=[{'key': key, 'label': value['label'], 'width': value['width'],
                    'height': value['height'], 'samples': value['samples'], 'hint': value['hint']}
                   for key, value in render_service.QUALITIES.items()],
        default_quality=SETTINGS['default_quality'],
        sample_available=SAMPLE_PLAN.is_file(),
        max_upload_mb=SETTINGS['max_upload_mb'],
    )


@app.get('/api/sample')
def sample_plan():
    if not SAMPLE_PLAN.is_file():
        return jsonify(error='示例图纸不存在，请检查 samples/sample-plan.pdf。'), 404
    return send_file(SAMPLE_PLAN, mimetype='application/pdf', download_name='示例方案图集.pdf')


def _upload():
    upload = request.files.get('file')
    if upload is None or not upload.filename:
        return None, None, ('请选择一份平面图 PDF。', 400)
    data = upload.read()
    if len(data) > app.config['MAX_CONTENT_LENGTH']:
        return None, None, (f'文件超过 {SETTINGS["max_upload_mb"]} MiB 上限。', 413)
    if not data:
        return None, None, ('PDF 文件为空。', 400)
    return data, upload.filename, None


def _truthy(value):
    return str(value or '').strip().lower() in {'1', 'true', 'yes', 'on'}


def prune_renders(limit=None):
    """Keep the newest N render jobs (PNG/GLB pairs) under output/renders."""
    limit = SETTINGS['max_keep_renders'] if limit is None else limit
    if not RENDER_DIR.is_dir():
        return 0
    groups = {}
    for path in RENDER_DIR.iterdir():
        if path.is_file() and path.suffix.lower() in ('.png', '.glb'):
            groups.setdefault(path.stem, []).append(path)
    ordered = sorted(groups.items(), key=lambda item: max(p.stat().st_mtime for p in item[1]), reverse=True)
    removed = 0
    for job_id, files in ordered[limit:]:
        for path in files:
            try:
                path.unlink()
            except OSError:
                pass
        with JOBS_LOCK:
            RENDER_JOBS.pop(job_id, None)
        removed += 1
    return removed


@app.post('/api/analyze')
def analyze_plan():
    data, filename, error = _upload()
    if error:
        return jsonify(error=error[0]), error[1]
    try:
        summary = render_service.analyze_plan(data, filename)
        return jsonify(summary=summary)
    except render_service.PlanError as exc:
        return jsonify(error=str(exc)), 422
    except Exception as exc:
        app.logger.info('PDF analyze rejected (%s)', type(exc).__name__)
        return jsonify(error='图纸解析失败，请确认是工作台导出的方案图集 PDF。'), 422


@app.post('/api/model')
def model_geometry():
    """Return the parsed measured geometry for native-plugin integrations."""
    from pdf_site_parser import StaleSheetError, parse_pdf

    data, filename, error = _upload()
    if error:
        return jsonify(error=error[0]), error[1]
    preview_style = request.form.get('preview_style') or None
    try:
        return jsonify(parse_pdf(data, preview_style=preview_style))
    except StaleSheetError as exc:
        return jsonify(error=str(exc)), 422
    except Exception as exc:
        app.logger.info('Model request rejected (%s)', type(exc).__name__)
        return jsonify(error='图纸解析失败，请确认是工作台导出的方案图集 PDF。'), 422


@app.post('/api/render')
def render_plan():
    data, filename, error = _upload()
    if error:
        return jsonify(error=error[0]), error[1]
    style = request.form.get('style') or 'xinjie'
    view = request.form.get('view') or 'southeast'
    quality = request.form.get('quality') or SETTINGS['default_quality']
    remove_furniture = _truthy(request.form.get('remove_furniture'))
    export_glb = _truthy(request.form.get('export_glb', '1'))
    try:
        job_id, metadata = render_service.submit_plan_render(
            data, style=style, view=view, quality=quality,
            remove_furniture=remove_furniture, export_glb=export_glb,
            timeout=SETTINGS['render_timeout_s'], filename=filename,
        )
    except render_service.BlenderNotFoundError as exc:
        return jsonify(error=str(exc)), 503
    except render_service.PlanError as exc:
        return jsonify(error=str(exc)), 422
    except Exception as exc:
        app.logger.info('Render request rejected (%s)', type(exc).__name__)
        return jsonify(error='图纸解析失败，请确认是工作台导出的方案图集 PDF。'), 422

    metadata['file'] = filename
    with JOBS_LOCK:
        RENDER_JOBS[job_id] = {
            **metadata,
            'queued_at': time.time(),
            'finished_at': None,
        }
    return jsonify(
        job_id=job_id,
        status_url=f'/api/render/status/{job_id}',
        meta=metadata,
    )


@app.get('/api/render/status/<rid>')
def render_status(rid):
    from blender_render import render_status as blender_status

    if not re.fullmatch(r'[0-9a-f]{32}', rid or ''):
        return jsonify(error='渲染任务编号无效。'), 404
    state = blender_status(rid)
    if state.get('status') == 'unknown':
        return jsonify(error='没有这个渲染任务。'), 404
    with JOBS_LOCK:
        meta = dict(RENDER_JOBS.get(rid) or {})
        job = RENDER_JOBS.get(rid)
        if job and state['status'] in ('done', 'failed') and not job.get('finished_at'):
            job['finished_at'] = time.time()
            meta['finished_at'] = job['finished_at']
    payload = {**state, **meta}
    queued_at = meta.get('queued_at')
    finished_at = meta.get('finished_at')
    if queued_at:
        payload['elapsed_s'] = round((finished_at or time.time()) - queued_at, 1)
    if state['status'] == 'done':
        prune_renders()
    return jsonify(payload)


@app.get('/renders/<filename>')
def render_file(filename):
    if not re.fullmatch(r'[0-9a-f]{32}\.(?:png|glb)', filename or ''):
        return jsonify(error='文件名无效。'), 404
    return send_from_directory(RENDER_DIR, filename)


def _open_when_ready(url):
    opener = build_opener(ProxyHandler({}))
    deadline = monotonic() + 10
    while monotonic() < deadline:
        try:
            with opener.open(url + 'api/health', timeout=1) as response:
                payload = json.load(response)
                ready = payload.get('service') == APP_NAME and payload.get('version') == APP_VERSION
        except (OSError, ValueError):
            ready = False
        if ready:
            if not webbrowser.open(url):
                print(f'请将以下本机网址复制到浏览器：{url}', flush=True)
            return
        sleep(.15)
    print('网页尚未自动打开。请复制上方打印的网址到浏览器。', flush=True)


def check_dependencies():
    import importlib.util

    checks = []
    for label, module in (('flask', 'flask'), ('pymupdf', 'pymupdf'), ('shapely', 'shapely'),
                          ('pypdf', 'pypdf'), ('ezdxf', 'ezdxf'),
                          ('conceptdesign', 'conceptdesign'),
                          ('skeleton', 'py_straight_skeleton')):
        spec = importlib.util.find_spec(module)
        checks.append((label, spec is not None, '已安装' if spec else '未安装'))
    checks.append(('示例图纸', SAMPLE_PLAN.is_file(), str(SAMPLE_PLAN)))
    rules = DATA_DIR / '03_规则库' / '新街街道_v1.json'
    checks.append(('规则数据', rules.is_file(), str(rules)))
    textures_ok = all((ROOT / 'assets' / 'textures' / name).is_dir()
                      for name in ('Plaster007_1K-JPG', 'Bricks059_1K-JPG', 'Tiles074_1K-JPG'))
    checks.append(('渲染贴图', textures_ok, str(ROOT / 'assets' / 'textures')))
    blender = render_service.blender_status()
    checks.append(('Blender', bool(blender.get('found')), blender.get('path') or blender.get('error') or '未找到'))
    return checks


def main():
    parser = argparse.ArgumentParser(description='农房平面图转效果图 · 本地 Web 服务')
    parser.add_argument('--config', help='config.json 路径（默认读取项目根目录）')
    parser.add_argument('--host', help='监听地址：127.0.0.1 / 0.0.0.0 / ::1')
    parser.add_argument('--port', type=int, help='监听端口，0 表示自动分配')
    parser.add_argument('--open', dest='open_browser', action='store_true', default=None, help='启动后自动打开浏览器')
    parser.add_argument('--no-open', dest='open_browser', action='store_false', help='不自动打开浏览器')
    parser.add_argument('--check', action='store_true', help='检查依赖、Blender、数据与示例后退出')
    parser.add_argument('--version', action='version', version=f'%(prog)s {APP_VERSION}')
    args = parser.parse_args()

    try:
        settings = load_config(args.config)
    except ValueError as error:
        print(f'配置错误：{error}', file=sys.stderr)
        return 2
    if args.host is not None:
        settings['host'] = args.host
    if args.port is not None:
        settings['port'] = args.port
    if args.open_browser is not None:
        settings['open_browser'] = args.open_browser
    settings['_effective_allow_remote'] = bool(
        settings['allow_remote'] or settings['host'] not in ('127.0.0.1', 'localhost', '::1')
    )
    SETTINGS.clear()
    SETTINGS.update(settings)
    app.config['MAX_CONTENT_LENGTH'] = int(settings['max_upload_mb']) * 1024 * 1024
    render_service.configure_blender(settings['blender_exe'])

    if args.check:
        failed = False
        for label, ok, detail in check_dependencies():
            print(f'{"OK  " if ok else "FAIL"}  {label:<10} {detail}')
            failed = failed or not ok
        return 1 if failed else 0

    prune_renders()
    blender = render_service.blender_status()
    if not blender.get('found'):
        print('提示：' + (blender.get('error') or '未找到 Blender，渲染将不可用。'), flush=True)

    ports = [0] if settings['port'] == 0 else [*range(settings['port'], min(65536, settings['port'] + 10)), 0]
    server = None
    for port in ports:
        try:
            server = make_server(settings['host'], port, app, threaded=True)
            break
        except (OSError, SystemExit):
            continue
    if server is None:
        print('无法在本机启动服务，请检查端口占用或防火墙设置。', file=sys.stderr)
        return 1

    url_host = '[::1]' if settings['host'] == '::1' else ('127.0.0.1' if settings['host'] == '0.0.0.0' else settings['host'])
    url = f'http://{url_host}:{server.server_port}/'
    print(f'农房平面图转效果图 · v{APP_VERSION}\nOpen: {url}\n按 Ctrl+C 停止本地服务。', flush=True)
    if settings['open_browser']:
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
