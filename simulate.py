"""Teacher-provided entry point: plug a student model into the simulator."""
import argparse
from pathlib import Path
import sys

from labkit import DiagnosisModel, Ns3Simulator, SimulationExperiment

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description='用学生决策树诊断新仿真，并观察教师控制策略的效果。')
    parser.add_argument('--model', type=Path, default=ROOT / 'outputs/student_model.joblib')
    parser.add_argument('--output', type=Path, default=ROOT / 'outputs/simulation')
    parser.add_argument('--seeds', type=int, default=2, help='每类新故障场景使用的种子数，默认 2')
    args = parser.parse_args()
    if not 1 <= args.seeds <= 10:
        parser.error('--seeds 应为 1 到 10，课堂默认 2 即可')
    if not args.model.is_file():
        print('找不到学生模型，请先完成 fit 方法并运行 python train.py。', file=sys.stderr)
        return 2
    try:
        model = DiagnosisModel.load(args.model)
        experiment = SimulationExperiment(Ns3Simulator(ROOT), model)
        experiment.run(args.output, seeds=args.seeds)
    except (ValueError, TypeError, FileNotFoundError, RuntimeError) as exc:
        print(f'仿真失败：{exc}', file=sys.stderr)
        return 1
    print(f'仿真验证完成，结果在：{args.output.resolve()}')
    print('请同时观察诊断正确率、业务延迟/丢包、吞吐和背景流代价。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
