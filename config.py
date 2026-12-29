"""Configuration loader for farmhouse-plan-to-render.

Precedence (lowest to highest):
    built-in defaults  ->  config.json  ->  PLANRENDER_* environment variables  ->  CLI flags
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_NAME = 'farmhouse-plan-to-render'
APP_VERSION = '1.2.0'

DEFAULTS = {
    'host': '127.0.0.1',
    'port': 8771,
    'open_browser': True,
    'allow_remote': False,
    'max_upload_mb': 16,
    'blender_exe': '',
    'render_timeout_s': 900,
    'default_quality': 'draft',
    'max_keep_renders': 100,
}

ENV_NAMES = {
    'host': 'PLANRENDER_HOST',
    'port': 'PLANRENDER_PORT',
    'open_browser': 'PLANRENDER_OPEN_BROWSER',
    'allow_remote': 'PLANRENDER_ALLOW_REMOTE',
    'max_upload_mb': 'PLANRENDER_MAX_UPLOAD_MB',
    'blender_exe': 'PLANRENDER_BLENDER_EXE',
    'render_timeout_s': 'PLANRENDER_RENDER_TIMEOUT_S',
    'default_quality': 'PLANRENDER_DEFAULT_QUALITY',
    'max_keep_renders': 'PLANRENDER_MAX_KEEP_RENDERS',
}

BOOL_TRUE = {'1', 'true', 'yes', 'on'}
BOOL_FALSE = {'0', 'false', 'no', 'off'}
QUALITIES = ('draft', 'standard', 'high')


def _bool(value, key):
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in BOOL_TRUE:
        return True
    if text in BOOL_FALSE:
        return False
    raise ValueError(f'配置项 {key} 需要 true/false，收到：{value!r}')


def _number(value, key, *, cast, minimum=None, maximum=None):
    try:
        number = cast(value)
    except (TypeError, ValueError):
        raise ValueError(f'配置项 {key} 需要数字，收到：{value!r}') from None
    if minimum is not None and number < minimum:
        raise ValueError(f'配置项 {key} 不能小于 {minimum}。')
    if maximum is not None and number > maximum:
        raise ValueError(f'配置项 {key} 不能大于 {maximum}。')
    return number


def load_config(path=None):
    """Return a validated configuration dict."""
    config = dict(DEFAULTS)
    candidate = Path(path) if path else Path(os.environ.get('PLANRENDER_CONFIG') or ROOT / 'config.json')
    if candidate.is_file():
        try:
            data = json.loads(candidate.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError) as error:
            raise ValueError(f'配置文件 {candidate} 无法读取：{error}') from None
        if not isinstance(data, dict):
            raise ValueError(f'配置文件 {candidate} 顶层必须是 JSON 对象。')
        for key in DEFAULTS:
            if key in data:
                config[key] = data[key]

    for key, env_name in ENV_NAMES.items():
        if env_name in os.environ and os.environ[env_name] != '':
            config[key] = os.environ[env_name]
    # Backwards-compatible with the original workbench variable name.
    if not os.environ.get('PLANRENDER_BLENDER_EXE') and os.environ.get('BLENDER_EXE'):
        if not config.get('blender_exe'):
            config['blender_exe'] = os.environ['BLENDER_EXE']

    config['host'] = str(config['host']).strip()
    if not config['host']:
        raise ValueError('配置项 host 不能为空。')
    config['port'] = _number(config['port'], 'port', cast=int, minimum=0, maximum=65535)
    config['open_browser'] = _bool(config['open_browser'], 'open_browser')
    config['allow_remote'] = _bool(config['allow_remote'], 'allow_remote')
    config['max_upload_mb'] = _number(config['max_upload_mb'], 'max_upload_mb', cast=int, minimum=1, maximum=512)
    config['blender_exe'] = str(config['blender_exe'] or '').strip()
    config['render_timeout_s'] = _number(config['render_timeout_s'], 'render_timeout_s', cast=int, minimum=30, maximum=7200)
    quality = str(config['default_quality'] or '').strip().lower()
    if quality not in QUALITIES:
        raise ValueError(f'配置项 default_quality 只能是 {"/".join(QUALITIES)}。')
    config['default_quality'] = quality
    config['max_keep_renders'] = _number(config['max_keep_renders'], 'max_keep_renders', cast=int, minimum=1, maximum=5000)
    return config
