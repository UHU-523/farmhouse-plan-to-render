"""Run with the Python environment of the trusted standalone application."""
import argparse
from pathlib import Path
import sys

parser = argparse.ArgumentParser(description=__doc__)
here = Path(__file__).resolve()
pointer = here.parents[1] / '.local-project'
default = Path(pointer.read_text('utf-8').strip()) if pointer.exists() else here.parents[3]
parser.add_argument('--project', type=Path, default=default, help='Trusted application directory')
parser.add_argument('pdf', type=Path)
parser.add_argument('--out', required=True, type=Path)
import subprocess
parser.add_argument('--views', nargs='+', default=['southeast'], choices=['southeast','aerial','south','west','southwest','all'])
parser.add_argument('--style', help='Default uses the original design')
parser.add_argument('--quality', default='draft', choices=['draft','standard','high'])
parser.add_argument('--glb', action='store_true', help='Also export model with the first view')
args = parser.parse_args()
root = args.project.resolve()
cli = root/'render_plan.py'
if not cli.is_file():
    parser.error('请用 --project 指向已安装的 farmhouse-plan-to-render 根目录')
if not args.pdf.is_file() or args.out.exists():
    parser.error('需要有效图集与尚不存在的输出目录')
views = ['southeast','aerial','south','west','southwest'] if 'all' in args.views else list(dict.fromkeys(args.views))
args.out.mkdir(parents=True, exist_ok=False)
for i, view in enumerate(views):
    png = args.out.resolve()/(view+'.png')
    cmd = [sys.executable,'-B','-X','utf8',str(cli),str(args.pdf.resolve()),'--view',view,'--out',str(png),'--quality',args.quality]
    if args.style:
        cmd.extend(['--style',args.style])
    if not args.glb or i:
        cmd.append('--no-glb')
    status = subprocess.run(cmd, cwd=root).returncode
    if status:
        sys.exit(f'{view} 失败，退出码 {status}，保留此前已完成的 {i} 张')
    with png.open('rb') as f:
        if f.read(8) != b'\x89PNG\r\n\x1a\n':
            sys.exit('PNG 文件异常，已停止')
    if args.glb and i == 0:
        with png.with_suffix('.glb').open('rb') as f:
            if f.read(4) != b'glTF':
                sys.exit('GLB 文件异常，已停止')
print(f'已生成 {len(views)} 张 PNG', args.out.resolve())
