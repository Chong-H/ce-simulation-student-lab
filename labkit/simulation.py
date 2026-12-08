"""教师提供：学生模型预测故障，固定控制规则执行，ns-3 复跑验证。"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, f1_score

from .contracts import FAULTS, FEATURES, LABELS
from .model import DiagnosisModel
from .runtime_backend import run_ce4
from .training import plotting, write_json


@dataclass(frozen=True)
class Detection:
    detected_at: float
    heal_at: float


class Ns3Simulator:
    """隔离 Python 与 ns-3 命令行/遥测协议，学生调用 run 即可。"""

    def __init__(self, root_dir=None):
        self.root_dir = Path(root_dir) if root_dir else Path(__file__).resolve().parents[1]

    def run(self, **parameters):
        return run_ce4(root_dir=self.root_dir, **parameters)

    @staticmethod
    def validate_replay(baseline, replay, heal_at):
        """相同种子的动作运行，必须在动作之前与基线逐窗一致。"""
        left = baseline.loc[baseline.t < heal_at, ['t'] + FEATURES].reset_index(drop=True)
        right = replay.loc[replay.t < heal_at, ['t'] + FEATURES].reset_index(drop=True)
        if left.shape != right.shape or not np.allclose(left.to_numpy(), right.to_numpy(),
                                                       rtol=0, atol=1e-9):
            raise AssertionError('动作前的遥测与基线不一致，不能作配对比较。')
        return len(left)


class DiagnosisController:
    """只接收模型和已观测遥测，不接收故障标签或故障注入时刻。"""

    def __init__(self, model, observe_at=2.0, consecutive=2, control_delay=0.5):
        if consecutive < 1 or control_delay < 0:
            raise ValueError('连续确认窗口数须为正，控制延迟须非负。')
        self.model = model
        self.observe_at = observe_at
        self.consecutive = consecutive
        self.control_delay = control_delay

    def detect(self, tele):
        observations = tele.loc[tele.t >= self.observe_at]
        if observations.empty:
            return None
        labels = self.model.predict(observations)
        count = 0
        for time, label in zip(observations.t, labels):
            count = count + 1 if label == 'Congestion' else 0
            if count >= self.consecutive:
                return Detection(float(time), float(time) + self.control_delay)
        return None


class SimulationExperiment:
    """把学生树用于新仿真；控制动作和统计程序均由教师提供。"""

    def __init__(self, simulator: Ns3Simulator, model: DiagnosisModel):
        self.simulator = simulator
        self.model = model
        self.controller = DiagnosisController(model)

    def run(self, output_dir, seeds=2) -> dict:
        if not 1 <= seeds <= 100:
            raise ValueError('seeds 请取 1 到 100。')
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        seed_values = list(range(30001, 30001 + seeds))
        predictions, records, events, series = [], [], [], []
        for label, fault in FAULTS.items():
            for seed in seed_values:
                print(f'新仿真诊断：{label}，seed={seed}', flush=True)
                tele, _ = self.simulator.run(fault=fault, seed=seed, bg=0.5,
                                             bgBurst=8, stop=9, measureAt=6)
                # 真值只在运行结束后用于评分；不进入模型或控制器。
                chosen = tele.loc[((tele.t >= 1.5) & (tele.t <= 3)) | (tele.t >= 4)].copy()
                chosen['actual'] = np.where(chosen.t <= 3, 'Normal', label)
                chosen['predicted'] = self.model.predict(chosen)
                chosen['scenario'] = label
                chosen['seed'] = seed
                predictions.append(chosen[['scenario', 'seed', 't', 'actual', 'predicted']])
        live = pd.concat(predictions, ignore_index=True)
        live.to_csv(output / 'live_predictions.csv', index=False, encoding='utf-8-sig')
        diagnosis = dict(accuracy=float(accuracy_score(live.actual, live.predicted)),
                         macro_f1=float(f1_score(live.actual, live.predicted, average='macro', zero_division=0)),
                         windows=len(live), seeds=seed_values,
                         classification_report=classification_report(live.actual, live.predicted,
                              labels=LABELS, output_dict=True, zero_division=0))
        write_json(output / 'live_diagnosis_metrics.json', diagnosis)
        for seed in seed_values:
            print(f'拥塞配对验证：seed={seed}', flush=True)
            parameters = dict(fault='congestion', seed=seed, bg=0.5, bgBurst=8,
                              faultAt=3, stop=18, measureAt=6, drain=2)
            baseline, before = self.simulator.run(**parameters)
            detection = self.controller.detect(baseline)
            active = detection is not None and detection.heal_at < parameters['stop']
            after_tele, after = baseline, before
            prefix = 0
            if active:
                # 教师固定策略：检测到拥塞后启用一倍传播 BDP 上限和优先级。
                # 学生的 AI 是故障分类树；这里没有第二个窗口学习模型。
                after_tele, after = self.simulator.run(**parameters, healAt=detection.heal_at,
                                                       aiCwnd=1, prio=1, cwndGain=1, reroute=0)
                prefix = self.simulator.validate_replay(baseline, after_tele, detection.heal_at)
                action_names = {a['action'] for a in after_tele.attrs.get('actions', [])}
                if not {'cwnd_gain', 'priority'} <= action_names:
                    raise AssertionError('ns-3 没有执行教师提供的窗口/优先级动作。')
            events.append(dict(seed=seed, detected=active,
                               detected_at=detection.detected_at if detection else None,
                               heal_at=detection.heal_at if active else None,
                               early_trigger=bool(detection and detection.detected_at < 3),
                               replay_prefix_windows=prefix,
                               replay_passed=True if active else None))
            for strategy, tele, summary in [('baseline', baseline, before),
                                              ('student_model_control', after_tele, after)]:
                records.append(dict(seed=seed, strategy=strategy, detected=active, **summary))
                series.append(tele.assign(seed=seed, strategy=strategy))
        comparison = pd.DataFrame(records)
        comparison.to_csv(output / 'congestion_comparison.csv', index=False, encoding='utf-8-sig')
        pd.DataFrame(events).to_csv(output / 'controller_events.csv', index=False, encoding='utf-8-sig')
        timeline = pd.concat(series, ignore_index=True)
        timeline.to_csv(output / 'congestion_timeseries.csv', index=False, encoding='utf-8-sig')
        metrics = ['rtt_ms', 'owd_ms', 'loss_pct', 'thr_mbps', 'bg_thr_mbps', 'bg_loss_pct']
        aggregate = comparison.groupby('strategy')[metrics].mean().reindex(['baseline', 'student_model_control'])
        summary = dict(diagnosis=diagnosis, scenarios_per_strategy=seeds,
                       measurement_interval=[6, 18], drain_s=2,
                       controller_policy=dict(aiCwnd=1, prio=1, cwndGain=1, reroute=0),
                       policy_description='学生故障树触发教师固定规则，非窗口策略学习',
                       controller_events=events,
                       mean_metrics=aggregate.to_dict(orient='index'),
                       loss_definition='区间内 IPv4 发送尝试排空后仍未接收的比例，包含重传',
                       replay_method='同种子离线确定性重放，非实时南向控制器')
        write_json(output / 'congestion_summary.json', summary)
        self._draw(aggregate, timeline, seed_values[0], events[0], output)
        return summary

    @staticmethod
    def _draw(aggregate, timeline, seed, event, output):
        plt = plotting()
        fig, axes = plt.subplots(1, 4, figsize=(15, 4.5))
        columns = [('rtt_ms', '业务 RTT / ms'), ('loss_pct', '业务 IP 尝试丢包 / %'),
                   ('thr_mbps', '业务吞吐 / Mbps'), ('bg_thr_mbps', '背景吞吐 / Mbps')]
        for ax, (column, title) in zip(axes, columns):
            values = aggregate[column].to_numpy()
            ax.bar(['基线', '学生模型触发'], values, color=['#b45a52', '#397f9f'])
            ax.set_title(title)
            ax.grid(axis='y', alpha=.2)
            for index, value in enumerate(values):
                ax.text(index, value, f'{value:.3f}', ha='center', va='bottom', fontsize=9)
        fig.suptitle('教师固定控制策略：模型检测决定是否启用；保留漏检场景')
        fig.tight_layout()
        fig.savefig(output / 'congestion_comparison.png', dpi=150)
        plt.close(fig)
        fig, axes = plt.subplots(2, 2, figsize=(12, 7), sharex=True)
        chosen = timeline.loc[timeline.seed == seed]
        for ax, (column, title) in zip(axes.ravel(), [
                ('thr_mbps', '业务吞吐 / Mbps'), ('rtt_ms', 'RTT / ms（无样本窗记 0）'),
                ('cwnd_pkts', '拥塞窗口 / 段'), ('queue_avg_pkts', '主链路出口队列 / 包')]):
            for strategy, color, label in [('baseline', '#b45a52', '基线'),
                                           ('student_model_control', '#397f9f', '学生模型触发')]:
                data = chosen.loc[chosen.strategy == strategy]
                ax.plot(data.t, data[column], label=label, color=color)
            ax.axvline(3, color='black', linestyle=':', label='故障注入（仅作图）')
            if event['heal_at'] is not None:
                ax.axvline(event['heal_at'], color='gray', linestyle='--', label='控制动作')
            ax.axvspan(6, 18, color='#c9d9e4', alpha=.2)
            ax.set_title(title)
            ax.grid(alpha=.2)
        axes[0, 0].legend(fontsize=8)
        for ax in axes[1]:
            ax.set_xlabel('仿真时间 / s')
        fig.suptitle(f'同种子配对仿真，seed={seed}')
        fig.tight_layout()
        fig.savefig(output / 'congestion_timeseries.png', dpi=150)
        plt.close(fig)
