"""教师维护的 ns-3 协议适配器，复用已验证的研究版解析逻辑。"""
import math
import os
import platform
import subprocess
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUN_SH = PROJECT_ROOT / 'ns3' / 'run_ce4.sh'
from .contracts import FEATURES
SUM_COLS = ['thr_mbps', 'rtt_ms', 'owd_ms', 'loss_pct', 'jitter_ms']
BG_COLS = ['bg_thr_mbps', 'bg_owd_ms', 'bg_loss_pct', 'bg_jitter_ms']


def _to_wsl_path(p):
    s = str(Path(p).resolve()).replace('\\', '/')
    return '/mnt/' + s[0].lower() + s[2:] if len(s) > 1 and s[1] == ':' else s


def _base_cmd(root_dir=None):
    run_sh = Path(root_dir or PROJECT_ROOT) / 'ns3' / 'run_ce4.sh'
    if platform.system() == 'Windows':
        return ['wsl', '-d', os.environ.get('WSL_DISTRO', 'Ubuntu'), '--',
                '/bin/bash', _to_wsl_path(run_sh)]
    return ['/bin/bash', str(run_sh)]


def parse_output(text):
    """Parse only documented records; fail on truncated/old simulator output."""
    rows, summary, bg, meta, actions, cwnd = [], None, None, {}, [], []
    cohorts, routes, topology = {}, [], []
    for line in text.splitlines():
        parts = line.strip().split(',')
        kind, values = parts[0], parts[1:]
        if kind == 'TELE':
            if len(values) != len(FEATURES) + 1:
                raise ValueError(f'Invalid TELE width: {line}')
            row = [float(v) for v in values]
            if not all(math.isfinite(v) for v in row):
                raise ValueError('Non-finite diagnostic telemetry')
            rows.append(row)
        elif kind in ('SUM', 'BG'):
            cols = SUM_COLS if kind == 'SUM' else BG_COLS
            if len(values) != len(cols):
                raise ValueError(f'Invalid {kind} width: {line}')
            result = dict(zip(cols, map(float, values)))
            if kind == 'SUM':
                if summary is not None:
                    raise ValueError('Duplicate SUM record')
                summary = result
            else:
                if bg is not None:
                    raise ValueError('Duplicate BG record')
                bg = result
        elif kind == 'META':
            for value in values:
                if '=' in value:
                    key, val = value.split('=', 1)
                    meta[key] = val
        elif kind == 'ACT':
            if len(values) < 3:
                raise ValueError(f'Invalid ACT record: {line}')
            actions.append({'t': float(values[0]), 'action': values[1],
                            'value': ','.join(values[2:])})
        elif kind == 'CWND':
            if len(values) != 3:
                raise ValueError(f'Invalid CWND record: {line}')
            cwnd.append(dict(zip(['t', 'old_bytes', 'new_bytes'], map(float, values))))
        elif kind == 'COHORT':
            if len(values) != 4:
                raise ValueError(f'Invalid COHORT record: {line}')
            flow, tx, rx, missing = values[0], *map(int, values[1:])
            if not 0 <= rx <= tx or missing != tx - rx:
                raise ValueError(f'Inconsistent COHORT counts: {line}')
            cohorts[flow] = dict(tx=tx, rx=rx, unreceived=missing)
        elif kind == 'ROUTE':
            routes.append(values)
        elif kind == 'TOPO':
            topology.append(values)
    if summary is None or bg is None or not rows or meta.get('schema') != '2':
        raise ValueError('Missing TELE/SUM/BG or schema=2 META; rebuild ce4 with bridge/csma')
    frame = pd.DataFrame(rows, columns=['t'] + FEATURES)
    if not frame.t.is_monotonic_increasing or frame.t.duplicated().any():
        raise ValueError('Telemetry timestamps must be unique and increasing')
    frame.attrs.update(metadata=meta, actions=actions, cwnd=cwnd,
                       cohorts=cohorts, routes=routes, topology=topology)
    summary.update(bg)
    for col in ['loss_pct', 'bg_loss_pct']:
        if math.isfinite(summary[col]) and not 0 <= summary[col] <= 100:
            raise ValueError(f'Invalid packet loss: {col}={summary[col]}')
    for flow, col in [('business', 'loss_pct'), ('background', 'bg_loss_pct')]:
        if flow in cohorts and cohorts[flow]['tx']:
            counts = cohorts[flow]
            if abs(summary[col] - 100 * counts['unreceived'] / counts['tx']) > .00001:
                raise ValueError(f'{flow} loss disagrees with transmission cohort')
            summary.update({f'{flow}_{key}': value for key, value in counts.items()})
    return frame, summary


def run_ce4(fault='none', bg=0.5, bgBurst=8.0, demand=0.0, faultAt=3.0,
            stop=18.0, measureAt=6.0, drain=2.0, healAt=-1.0, aiCwnd=0,
            prio=0, reroute=0, cwndGain=1.0, traceCwnd=0, seed=1, timeout=300,
            root_dir=None):
    params = dict(fault=fault, bg=bg, bgBurst=bgBurst, demand=demand, faultAt=faultAt,
                  stop=stop, measureAt=measureAt, drain=drain, healAt=healAt,
                  aiCwnd=int(aiCwnd), prio=int(prio), reroute=int(reroute),
                  cwndGain=cwndGain, traceCwnd=int(traceCwnd), seed=int(seed))
    result = subprocess.run(_base_cmd(root_dir) + [f'--{k}={v}' for k, v in params.items()],
                            capture_output=True, timeout=timeout)
    stderr = result.stderr.decode('utf-8', errors='replace')
    stdout = result.stdout.decode('utf-8', errors='replace')
    if result.returncode != 0:
        raise RuntimeError(f'ce4 failed ({result.returncode}), params={params}\n{stderr[-3000:]}')
    try:
        tele, summary = parse_output(stdout)
    except (ValueError, TypeError) as exc:
        raise RuntimeError(f'Invalid ce4 output: {exc}\n{stderr[-1000:]}\n{stdout[-1500:]}') from exc
    tele.attrs['parameters'] = params
    for key, expected in [('measure_at', measureAt), ('stop', stop), ('drain', drain)]:
        if key not in tele.attrs['metadata'] or not math.isclose(
                float(tele.attrs['metadata'][key]), float(expected), abs_tol=1e-6):
            raise RuntimeError(f'Simulator ignored requested {key}={expected}')
    return tele, summary
