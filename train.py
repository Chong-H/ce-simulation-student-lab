"""Teacher-provided entry point: invoke the student's one training method."""
import argparse
from pathlib import Path
import sys

from labkit import FaultDataset, TrainingWorkflow
from student.train_model import StudentDecisionTreeTrainer

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description='训练并评估学生的故障诊断决策树。')
    parser.add_argument('--data', type=Path, default=ROOT / 'data')
    parser.add_argument('--output', type=Path, default=ROOT / 'outputs')
    args = parser.parse_args()
    workflow = TrainingWorkflow(FaultDataset(args.data), StudentDecisionTreeTrainer())
    try:
        workflow.run(args.output)
    except NotImplementedError as exc:
        print(f'尚未完成训练任务：{exc}', file=sys.stderr)
        return 2
    except (ValueError, TypeError, FileNotFoundError) as exc:
        print(f'训练失败：{exc}', file=sys.stderr)
        return 1
    print('训练及测试完成。')
    print(f'模型：{args.output.resolve() / "student_model.joblib"}')
    print(f'测试报告：{args.output.resolve() / "training_metrics.json"}')
    print('下一步：python simulate.py --model outputs/student_model.joblib')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
