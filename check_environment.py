"""Check the teacher-provided teaching environment without a trained model."""
import argparse
import importlib
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description='检查数据、Python依赖以及教师部署的ns-3。')
    parser.add_argument('--training-only', action='store_true', help='只检查离线训练环境')
    args = parser.parse_args()
    if sys.version_info < (3, 9):
        print('Python版本过低，请使用教师提供的Python 3.11环境。')
        return 1
    print(f'Python {platform.python_version()} / {platform.system()}')
    missing = []
    for name in ['numpy', 'pandas', 'sklearn', 'joblib', 'matplotlib']:
        try:
            module = importlib.import_module(name)
            print(f'[通过] {name} {getattr(module, "__version__", "")}')
        except ImportError:
            missing.append(name)
    if missing:
        print('依赖缺失：' + ', '.join(missing) + '。请使用教师配置的 ce4-ns3 环境。')
        return 1
    from labkit import FaultDataset
    try:
        split = FaultDataset(ROOT / 'data').load()
    except (ValueError, FileNotFoundError) as exc:
        print(f'[失败] 教师数据集：{exc}')
        return 1
    print(f'[通过] 固定数据集：训练 {len(split.X_train)} 行，测试 {len(split.X_test)} 行。')
    print('[说明] 学生训练方法尚未实现时，这项环境检查仍可通过。')
    if args.training_only or platform.system() == 'Windows':
        print('离线训练环境可用。仿真步骤请在教师提供的Linux虚拟机中完成。')
        return 0
    from labkit import Ns3Simulator
    try:
        tele, _ = Ns3Simulator(ROOT).run(fault='none', seed=40001, stop=3,
                                         faultAt=2, measureAt=1.5, drain=1,
                                         timeout=30)
        if tele.attrs['metadata'].get('topology') != '2bridges_3routers':
            raise ValueError('检测到旧版网络场景，请教师重新构建本包中的 ce4。')
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f'[失败] ns-3或遥测接口未就绪：{exc}。请联系教师完成部署。')
        return 1
    print('[通过] ns-3短仿真及遥测接口就绪。可以开始实现 student/train_model.py 中的 fit。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
