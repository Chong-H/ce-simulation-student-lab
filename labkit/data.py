"""读取教师准备的数据；学生不需要重新生成或切分数据。"""
from pathlib import Path

import numpy as np
import pandas as pd

from .contracts import DataSplit, FEATURES, LABELS


def feature_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """统一列顺序；明确排除 run_id、时间、seed 与标签。"""
    if not isinstance(frame, pd.DataFrame):
        raise TypeError('特征必须是 pandas.DataFrame。')
    missing = set(FEATURES) - set(frame.columns)
    if missing:
        raise ValueError('缺少特征列：' + ', '.join(sorted(missing)))
    if frame.columns.duplicated().any():
        raise ValueError('输入中存在重复列名。')
    try:
        selected = frame.loc[:, FEATURES].apply(pd.to_numeric, errors='raise')
    except (ValueError, TypeError) as error:
        raise ValueError('13 个特征必须都是数值。') from error
    if not np.isfinite(selected.to_numpy(dtype=float)).all():
        raise ValueError('特征包含空值或无穷值，请检查输入数据。')
    return selected


class FaultDataset:
    """教师提供 train.csv/test.csv，按整次仿真隔离。"""

    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)

    def load(self) -> DataSplit:
        frames = []
        for name in ['train.csv', 'test.csv']:
            path = self.data_dir / name
            if not path.is_file():
                raise FileNotFoundError(f'缺少教师数据：{path}')
            frame = pd.read_csv(path)
            if frame.empty or not {'run_id', 'label'} <= set(frame.columns):
                raise ValueError(f'{name} 必须包含非空 run_id、label 和特征列。')
            if frame.run_id.isna().any() or frame.label.isna().any():
                raise ValueError(f'{name} 的 run_id 或 label 为空。')
            if not set(frame.label) <= set(LABELS):
                raise ValueError(f'{name} 包含未知故障类别。')
            feature_frame(frame)
            frames.append(frame)
        train, test = frames
        if set(train.run_id) & set(test.run_id):
            raise ValueError('训练集与测试集出现同一次仿真，不能用于评价。')
        if set(train.label) != set(LABELS) or set(test.label) != set(LABELS):
            raise ValueError('教师训练/测试数据必须均包含正常与五类故障。')
        metadata = lambda frame: frame[[c for c in ['run_id', 'seed', 't']
                                        if c in frame.columns]].copy()
        return DataSplit(feature_frame(train), feature_frame(test),
                         train.label.copy(), test.label.copy(),
                         metadata(train), metadata(test))
