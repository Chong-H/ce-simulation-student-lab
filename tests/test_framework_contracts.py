"""教师接口契约检查，不包含学生训练方法的参考答案。

尚未完成学生练习时，可单独运行：
    python -m unittest discover -s tests -p test_framework_contracts.py -v
"""
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd
from sklearn.exceptions import NotFittedError
from sklearn.tree import DecisionTreeClassifier

LAB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB_ROOT))

from labkit import (
    FEATURES, LABELS, DiagnosisController, DiagnosisModel, FaultDataset,
    Ns3Simulator, TrainingAlgorithm, TrainingWorkflow,
)


def telemetry(times, congested=()):
    frame = pd.DataFrame(0.0, index=range(len(times)), columns=FEATURES)
    frame.insert(0, 't', times)
    frame.loc[frame.t.isin(congested), 'queue_drops'] = 1.0
    return frame


class ObservableDiagnosis:
    """测试替身：只读取观测特征，不读取故障标签或注入时间。"""

    def predict(self, frame):
        return np.where(frame['queue_drops'].to_numpy() > 0, 'Congestion', 'Normal')


class UnfittedTrainer(TrainingAlgorithm):
    def fit(self, X_train, y_train):
        # 故意返回未训练对象，用于检查教师框架是否阻止无效产物。
        return DecisionTreeClassifier()


class MissingImplementation(TrainingAlgorithm):
    def fit(self, X_train, y_train):
        raise NotImplementedError('student-task-not-done')


class FrameworkContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = FaultDataset(LAB_ROOT / 'data')
        cls.split = cls.dataset.load()

    def temporary_data(self, directory):
        target = Path(directory)
        for name in ['train.csv', 'test.csv']:
            source = pd.read_csv(LAB_ROOT / 'data' / name)
            source.to_csv(target / name, index=False)
        return target

    def test_dataset_exposes_exactly_the_13_observable_features(self):
        self.assertEqual(len(FEATURES), 13)
        self.assertEqual(list(self.split.X_train.columns), list(FEATURES))
        self.assertEqual(list(self.split.X_test.columns), list(FEATURES))
        self.assertFalse({'label', 'fault_label', 'run_id', 'seed', 't', 'bgBurst'} & set(FEATURES))
        self.assertEqual(set(self.split.y_train.unique()), set(LABELS))
        self.assertEqual(set(self.split.y_test.unique()), set(LABELS))

    def test_fixed_training_and_test_runs_do_not_overlap(self):
        train_runs = set(self.split.train_metadata['run_id'])
        test_runs = set(self.split.test_metadata['run_id'])
        self.assertTrue(train_runs)
        self.assertTrue(test_runs)
        self.assertFalse(train_runs & test_runs)

    def test_dataset_rejects_overlapping_run_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = self.temporary_data(directory)
            train = pd.read_csv(folder / 'train.csv')
            test = pd.read_csv(folder / 'test.csv')
            test.loc[0, 'run_id'] = train.loc[0, 'run_id']
            test.to_csv(folder / 'test.csv', index=False)
            with self.assertRaises(ValueError):
                FaultDataset(folder).load()

    def test_dataset_rejects_a_missing_feature(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = self.temporary_data(directory)
            train = pd.read_csv(folder / 'train.csv').drop(columns=[FEATURES[0]])
            train.to_csv(folder / 'train.csv', index=False)
            with self.assertRaises(ValueError):
                FaultDataset(folder).load()

    def test_dataset_rejects_nonfinite_values(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = self.temporary_data(directory)
            train = pd.read_csv(folder / 'train.csv')
            train.loc[0, FEATURES[0]] = np.inf
            train.to_csv(folder / 'train.csv', index=False)
            with self.assertRaises(ValueError):
                FaultDataset(folder).load()

    def test_dataset_rejects_an_unknown_label(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = self.temporary_data(directory)
            train = pd.read_csv(folder / 'train.csv')
            train.loc[0, 'label'] = 'Unknown_Fault'
            train.to_csv(folder / 'train.csv', index=False)
            with self.assertRaises(ValueError):
                FaultDataset(folder).load()

    def test_model_rejects_an_unfitted_tree(self):
        with self.assertRaises(NotFittedError):
            DiagnosisModel(DecisionTreeClassifier())

    def test_model_rejects_a_wrong_estimator_type(self):
        with self.assertRaises(TypeError):
            DiagnosisModel(object())

    def test_workflow_rejects_an_unfitted_training_result(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(NotFittedError):
                TrainingWorkflow(self.dataset, UnfittedTrainer()).run(directory)

    def test_workflow_does_not_replace_an_unfinished_student_task(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(NotImplementedError) as error:
                TrainingWorkflow(self.dataset, MissingImplementation()).run(directory)
            self.assertIn('StudentDecisionTreeTrainer.fit', str(error.exception))
            self.assertIsInstance(error.exception.__cause__, NotImplementedError)

    def test_controller_can_detect_before_the_nominal_fault_time(self):
        frame = telemetry([1.5, 2.0, 2.5, 3.0, 3.5], congested=[2.0, 2.5])
        decision = DiagnosisController(ObservableDiagnosis()).detect(frame)
        self.assertIsNotNone(decision)
        self.assertEqual(decision.detected_at, 2.5)
        self.assertEqual(decision.heal_at, 3.0)

    def test_controller_requires_consecutive_congestion_observations(self):
        frame = telemetry([2.0, 2.5, 3.0, 3.5], congested=[2.0, 3.0, 3.5])
        decision = DiagnosisController(ObservableDiagnosis()).detect(frame)
        self.assertEqual(decision.detected_at, 3.5)
        self.assertEqual(decision.heal_at, 4.0)

    def test_controller_does_not_act_without_a_congestion_prediction(self):
        self.assertIsNone(DiagnosisController(ObservableDiagnosis()).detect(telemetry([2.0, 2.5, 3.0])))

    def test_controller_warmup_is_independent_of_the_fault_time(self):
        frame = telemetry([1.0, 1.5, 2.0, 2.5], congested=[1.0, 1.5])
        self.assertIsNone(DiagnosisController(ObservableDiagnosis()).detect(frame))

    def test_replay_allows_changes_only_at_or_after_the_action(self):
        baseline = telemetry([2.0, 2.5, 3.0])
        replay = baseline.copy()
        replay.loc[replay.t == 3.0, FEATURES[0]] = 10.0
        Ns3Simulator.validate_replay(baseline, replay, 3.0)
        replay.loc[replay.t == 2.5, FEATURES[0]] = 1.0
        with self.assertRaises(AssertionError):
            Ns3Simulator.validate_replay(baseline, replay, 3.0)


if __name__ == '__main__':
    unittest.main()
