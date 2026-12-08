"""教师定义的唯一训练接口与固定输入约定。"""
from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd
from sklearn.tree import DecisionTreeClassifier

FEATURES = [
    'thr_mbps', 'rtt_ms', 'cwnd_pkts', 'cwnd_cuts', 'queue_avg_pkts',
    'queue_drops', 'link_util_pct', 'drop_no_route', 'drop_ttl',
    'drop_if_down', 'rx_err_core', 'rx_err_access', 'if_oper_up',
]
LABELS = ['Normal', 'Congestion', 'Link_Down', 'Port_Blocked',
          'VLAN_Conflict', 'Routing_Error']
FAULTS = dict(zip(LABELS, ['none', 'congestion', 'link_down',
                          'port_blocked', 'vlan_conflict', 'routing_error']))


@dataclass
class DataSplit:
    """固定训练/测试数据；metadata 仅用于核查，不送入模型。"""
    X_train: pd.DataFrame
    X_test: pd.DataFrame
    y_train: pd.Series
    y_test: pd.Series
    train_metadata: pd.DataFrame
    test_metadata: pd.DataFrame


class TrainingAlgorithm(ABC):
    """学生训练器的接口。教师工作流只依赖这个接口。"""

    @abstractmethod
    def fit(self, X_train: pd.DataFrame,
            y_train: pd.Series) -> DecisionTreeClassifier:
        """只用训练集训练并返回一棵已拟合的 sklearn 决策树。"""
        raise NotImplementedError
