"""本实验唯一需要学生修改的代码文件。"""
import pandas as pd
from sklearn.tree import DecisionTreeClassifier

from labkit import TrainingAlgorithm


class StudentDecisionTreeTrainer(TrainingAlgorithm):
    """接收教师准备的训练集，返回已经训练好的 sklearn 决策树。"""

    def fit(self, X_train: pd.DataFrame, y_train: pd.Series) -> DecisionTreeClassifier:
        """只用传入的训练集学习模型；不要读取测试集或仿真故障标签。

        X_train: 只包含约定的 13 个数值特征，列顺序已固定。
        y_train: 对应每一行的六类故障标签。
        返回值: 已调用训练接口的 DecisionTreeClassifier 对象。
        """
        # TODO 学生完成这一处：
        # 1. 创建决策树分类器，自行选择合理的 criterion、max_depth 等参数。
        # 2. 使用 X_train、y_train 训练，固定 random_state 便于复现。
        # 3. 返回训练完成的分类器对象，不要返回预测数组或准确率。
        raise NotImplementedError('请完成 student/train_model.py 中的 fit 方法，再运行 python train.py。')
