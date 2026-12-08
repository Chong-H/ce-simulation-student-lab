"""学生完成 fit 后运行的验收；这里没有训练实现或教师模型回退。

默认练习中的 NotImplementedError 会明确使本组测试失败。
    python -m unittest discover -s tests -v
"""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils.validation import check_is_fitted

LAB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB_ROOT))

from labkit import FEATURES, LABELS, DiagnosisModel, FaultDataset, TrainingAlgorithm, TrainingWorkflow
from student.train_model import StudentDecisionTreeTrainer


class StudentModelContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = FaultDataset(LAB_ROOT / 'data')
        cls.split = cls.dataset.load()
        cls.estimator = StudentDecisionTreeTrainer().fit(cls.split.X_train, cls.split.y_train)
        cls.model = DiagnosisModel(cls.estimator)

    def test_fit_returns_a_fitted_decision_tree(self):
        self.assertIsInstance(self.estimator, DecisionTreeClassifier)
        check_is_fitted(self.estimator)
        self.assertEqual(self.estimator.n_features_in_, len(FEATURES))

    def test_predictions_cover_the_input_and_use_known_labels(self):
        prediction = self.model.predict(self.split.X_test)
        self.assertEqual(len(prediction), len(self.split.X_test))
        self.assertTrue(set(prediction) <= set(LABELS))

    def test_feature_order_and_extra_metadata_cannot_change_predictions(self):
        expected = self.model.predict(self.split.X_test)
        frame = self.split.X_test.loc[:, list(reversed(FEATURES))].copy()
        frame['label'] = 'Unused_Metadata'
        frame['run_id'] = 'Unused_Run'
        np.testing.assert_array_equal(self.model.predict(frame), expected)

    def test_prediction_rejects_a_missing_feature(self):
        with self.assertRaises(ValueError):
            self.model.predict(self.split.X_test.drop(columns=[FEATURES[0]]))

    def test_prediction_rejects_nonfinite_input(self):
        frame = self.split.X_test.copy()
        frame.loc[frame.index[0], FEATURES[0]] = np.inf
        with self.assertRaises(ValueError):
            self.model.predict(frame)

    def test_prediction_requires_a_dataframe(self):
        with self.assertRaises(TypeError):
            self.model.predict(self.split.X_test.to_numpy())

    def test_save_and_load_preserve_predictions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'student_model.joblib'
            self.model.save(path)
            self.assertTrue(path.is_file())
            restored = DiagnosisModel.load(path)
            np.testing.assert_array_equal(restored.predict(self.split.X_test), self.model.predict(self.split.X_test))

    def test_invalid_model_labels_are_rejected(self):
        invalid = deepcopy(self.estimator)
        invalid.classes_ = np.asarray(['Unknown_Fault'] * len(invalid.classes_))
        with self.assertRaises(ValueError):
            DiagnosisModel(invalid)

    def test_teacher_workflow_uses_the_student_trainer_and_writes_a_model(self):
        class RecordingTrainer(TrainingAlgorithm):
            def fit(self, X_train, y_train):
                self.received_X = X_train.copy()
                self.received_y = y_train.copy()
                self.estimator = StudentDecisionTreeTrainer().fit(X_train, y_train)
                return self.estimator

        trainer = RecordingTrainer()
        with tempfile.TemporaryDirectory() as directory:
            result = TrainingWorkflow(self.dataset, trainer).run(directory)
            self.assertIsInstance(result, dict)
            pd.testing.assert_frame_equal(trainer.received_X, self.split.X_train)
            pd.testing.assert_series_equal(trainer.received_y, self.split.y_train)
            saved = Path(directory) / 'student_model.joblib'
            self.assertTrue(saved.is_file())
            restored = DiagnosisModel.load(saved)
            np.testing.assert_array_equal(
                restored.predict(self.split.X_test), trainer.estimator.predict(self.split.X_test)
            )


if __name__ == '__main__':
    unittest.main()
