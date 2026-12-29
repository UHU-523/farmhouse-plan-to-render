"""Headless CLI for farmhouse-plan-to-render.

Examples:
    python render_plan.py samples/sample-plan.pdf --style suzhou --view southeast --quality draft --out renders/sample.png
    python render_plan.py samples/sample-plan.pdf --view aerial --quality standard --out renders/aerial.png --remove-furniture
    python render_plan.py --check
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from config import APP_VERSION, load_config
import render_service


def _print_progress(state, started):
    status = state.get('status')
    if status in ('queued', 'running'):
        label = '排队中' if status == 'queued' else '渲染中'
        print(f'[{time.time() - started:5.1f}s] {label}…', file=sys.stderr, flush=True)


def run(args):
    settings = load_config(args.config)
    style = args.style
    if style and style not in render_service.STYLES:
        print(f'未知风貌 {style}，可选：{", ".join(render_service.STYLE_ORDER)}', file=sys.stderr)
        return 2
    if args.view not in render_service.VIEWS:
        print(f'未知视角 {args.view}，可选：{", ".join(render_service.VIEW_ORDER)}', file=sys.stderr)
        return 2
    if args.quality not in render_service.QUALITIES:
        print(f'未知档位 {args.quality}，可选：{", ".join(render_service.QUALITY_ORDER)}', file=sys.stderr)
        return 2
    render_service.configure_blender(args.blender or settings.get('blender_exe'))

    if args.check:
        blender = render_service.blender_status()
        print(f'farmhouse-plan-to-render v{APP_VERSION}')
        print(f'Blender: {"OK" if blender["found"] else "MISSING"} {blender.get("path") or blender.get("error")}')
        print('Styles : ' + ', '.join(render_service.STYLES))
        print('Views  : ' + ', '.join(render_service.VIEWS))
        print('Quality: ' + ', '.join(f'{key}({value["width"]}x{value["height"]},{value["samples"]}s)'
                                     for key, value in render_service.QUALITIES.items()))
        return 0 if blender['found'] else 1

    pdf = Path(args.pdf)
    if not pdf.is_file():
        print(f'找不到 PDF：{pdf}', file=sys.stderr)
        return 2
    data = pdf.read_bytes()
    if not style:
        try:
            summary = render_service.analyze_plan(data, pdf.name)
        except render_service.PlanError as error:
            print(str(error), file=sys.stderr)
            return 2
        style = summary.get('original_style') or 'xinjie'
        print(f'使用图纸原始风貌：{style} ({summary.get("original_style_label", "")})', file=sys.stderr)

    timeout = args.timeout or settings['render_timeout_s']
    started = time.time()
    try:
        job_id, metadata = render_service.submit_plan_render(
            data, style=style, view=args.view, quality=args.quality,
            remove_furniture=args.remove_furniture, export_glb=not args.no_glb,
            timeout=timeout, filename=pdf.name,
        )
    except (render_service.PlanError, render_service.BlenderNotFoundError) as error:
        print(str(error), file=sys.stderr)
        return 2

    from blender_render import RENDER_OUT, render_status

    print(f'任务 {job_id} · 风格 {style} · 视角 {args.view} · 档位 {args.quality}', file=sys.stderr, flush=True)
    last = None
    while True:
        state = render_status(job_id)
        if state.get('status') != last:
            last = state.get('status')
            _print_progress(state, started)
        if state.get('status') == 'done':
            png = RENDER_OUT / f'{job_id}.png'
            glb = RENDER_OUT / f'{job_id}.glb'
            result = {
                'job_id': job_id,
                'png': str(png),
                'glb': str(glb) if glb.is_file() else None,
                'elapsed_s': round(time.time() - started, 1),
                'meta': metadata,
            }
            if args.out:
                out_png = Path(args.out).expanduser().resolve()
                out_png.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(png, out_png)
                result['png'] = str(out_png)
                if glb.is_file():
                    out_glb = out_png.with_suffix('.glb')
                    shutil.copyfile(glb, out_glb)
                    result['glb'] = str(out_glb)
            print(f'完成，用时 {result["elapsed_s"]} 秒')
            print(result['png'])
            if result['glb']:
                print(result['glb'])
            return 0
        if state.get('status') == 'failed':
            print('渲染失败：' + (state.get('error') or '未知错误'), file=sys.stderr)
            return 1
        time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description='农房平面图转效果图 · 命令行渲染')
    parser.add_argument('pdf', nargs='?', help='平面图 PDF 路径')
    parser.add_argument('--config', help='config.json 路径')
    parser.add_argument('--style', help='建筑风貌，省略则使用图纸原始风貌')
    parser.add_argument('--view', default='southeast',
                        choices=render_service.VIEW_ORDER, help='渲染视角')
    parser.add_argument('--quality', default=None,
                        choices=render_service.QUALITY_ORDER, help='渲染档位')
    parser.add_argument('--remove-furniture', action='store_true', help='移除图纸家具')
    parser.add_argument('--no-glb', action='store_true', help='不导出 GLB 模型')
    parser.add_argument('--out', help='PNG 输出路径；GLB 将保存到同名的 .glb 文件')
    parser.add_argument('--timeout', type=int, help='Blender 渲染超时（秒）')
    parser.add_argument('--blender', help='blender.exe 路径')
    parser.add_argument('--check', action='store_true', help='检查 Blender 与环境后退出')
    parser.add_argument('--version', action='version', version=f'%(prog)s {APP_VERSION}')
    args = parser.parse_args()
    if args.quality is None:
        args.quality = load_config(args.config)['default_quality']
    if not args.check and not args.pdf:
        parser.error('请提供 PDF 路径，或使用 --check。')
    raise SystemExit(run(args))


if __name__ == '__main__':
    raise SystemExit(main())
