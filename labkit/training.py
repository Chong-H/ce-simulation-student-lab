"""教师完成评价、画图和保存，学生只完成训练器的 fit。"""
import json
from pathlib import Path

import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.tree import export_text

from .contracts import FEATURES, LABELS, TrainingAlgorithm
from .data import FaultDataset
from .model import DiagnosisModel


def plotting():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams['font.sans-serif'] = ['Noto Sans CJK SC', 'Microsoft YaHei', 'SimHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False
    return plt


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False,
                                    allow_nan=False), encoding='utf-8')


class TrainingWorkflow:
    """通过组合接收教师数据与学生训练器，无额外框架依赖。"""

    def __init__(self, dataset: FaultDataset, trainer: TrainingAlgorithm):
        self.dataset = dataset
        self.trainer = trainer

    def run(self, output_dir) -> dict:
        split = self.dataset.load()
        try:
            estimator = self.trainer.fit(split.X_train.copy(), split.y_train.copy())
        except NotImplementedError as error:
            raise NotImplementedError('请先完成 student/train_model.py 中的 '
                                      f'StudentDecisionTreeTrainer.fit，再运行 train.py。原始提示：{error}') from error
        model = DiagnosisModel(estimator)
        predicted = model.predict(split.X_test)
        metrics = dict(accuracy=float(accuracy_score(split.y_test, predicted)),
                       macro_f1=float(f1_score(split.y_test, predicted, average='macro', zero_division=0)),
                       train_rows=len(split.X_train), test_rows=len(split.X_test),
                       train_runs=int(split.train_metadata.run_id.nunique()),
                       test_runs=int(split.test_metadata.run_id.nunique()),
                       features=FEATURES, labels=LABELS,
                       max_depth=estimator.max_depth, tree_depth=estimator.get_depth(),
                       classification_report=classification_report(split.y_test, predicted,
                            labels=LABELS, output_dict=True, zero_division=0))
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        model.save(output / 'student_model.joblib')
        write_json(output / 'training_metrics.json', metrics)
        predictions = split.test_metadata.copy()
        predictions['actual'] = split.y_test.to_numpy()
        predictions['predicted'] = predicted
        predictions.to_csv(output / 'test_predictions.csv', index=False, encoding='utf-8-sig')
        (output / 'decision_tree_rules.txt').write_text(
            export_text(estimator, feature_names=FEATURES), encoding='utf-8')
        self._draw_confusion(split.y_test, predicted, metrics['accuracy'], output)
        return metrics

    @staticmethod
    def _draw_confusion(actual, predicted, accuracy, output):
        plt = plotting()
        matrix = confusion_matrix(actual, predicted, labels=LABELS)
        fig, ax = plt.subplots(figsize=(10, 7))
        plot = ax.imshow(matrix, cmap='Blues')
        fig.colorbar(plot, ax=ax)
        ax.set_xticks(range(len(LABELS)), LABELS, rotation=30, ha='right')
        ax.set_yticks(range(len(LABELS)), LABELS)
        for row in range(len(LABELS)):
            for column in range(len(LABELS)):
                ax.text(column, row, str(matrix[row, column]), ha='center', va='center',
                        color='white' if matrix[row, column] > matrix.max() / 2 else 'black')
        ax.set(xlabel='预测类别', ylabel='真实类别', title=f'学生决策树测试集混淆矩阵，准确率 {accuracy:.2%}')
        fig.tight_layout()
        fig.savefig(output / 'confusion_matrix.png', dpi=150)
        plt.close(fig)
