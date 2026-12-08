"""教师提供的模型保存、加载与预测接口。"""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils.validation import check_is_fitted

from .contracts import FEATURES, LABELS
from .data import feature_frame

MODEL_SCHEMA = 'ce-student-decision-tree-v1'


class DiagnosisModel:
    """包装学生返回的决策树，让仿真不依赖学生的训练细节。"""

    def __init__(self, estimator: DecisionTreeClassifier):
        if not isinstance(estimator, DecisionTreeClassifier):
            raise TypeError('fit 必须返回 sklearn.tree.DecisionTreeClassifier。')
        check_is_fitted(estimator)
        if estimator.n_features_in_ != len(FEATURES):
            raise ValueError('决策树输入数量必须等于教师提供的 13 个特征。')
        if hasattr(estimator, 'feature_names_in_') and list(estimator.feature_names_in_) != FEATURES:
            raise ValueError('决策树特征顺序不正确，请直接使用 X_train 训练。')
        if set(map(str, estimator.classes_)) != set(LABELS):
            raise ValueError('请使用完整训练集，保留六类英文标签。')
        self.estimator = estimator

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        frame = feature_frame(features)
        if frame.empty:
            return np.array([], dtype=str)
        predicted = self.estimator.predict(frame)
        if len(predicted) != len(frame) or not set(predicted) <= set(LABELS):
            raise ValueError('模型没有返回有效的故障类别。')
        return predicted

    def save(self, path) -> Path:
        output = Path(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(output.suffix + '.tmp')
        joblib.dump(dict(schema=MODEL_SCHEMA, features=FEATURES,
                         labels=LABELS, sklearn_version=sklearn.__version__,
                         estimator=self.estimator), temporary, compress=3)
        temporary.replace(output)
        return output

    @classmethod
    def load(cls, path):
        """加载本实验自己训练并保存的模型文件。"""
        source = Path(path)
        if not source.is_file():
            raise FileNotFoundError(f'找不到模型 {source}，请先完成并运行 train.py。')
        bundle = joblib.load(source)
        if (not isinstance(bundle, dict) or bundle.get('schema') != MODEL_SCHEMA
                or bundle.get('features') != FEATURES or bundle.get('labels') != LABELS):
            raise ValueError('模型格式或特征定义不匹配，请使用本教学包重新训练。')
        return cls(bundle['estimator'])
