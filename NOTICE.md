# 来源、数据与许可说明

本仓库的项目代码、教学说明、项目自绘图片和项目生成的模拟数据采用 **GPL-2.0-only**。许可证全文见 [LICENSE](LICENSE)。该声明不改变第三方依赖自身的许可证。

## 网络仿真依赖

- 网络仿真使用 [ns-3.43](https://www.nsnam.org/releases/ns-3-43/)。安装脚本从官方站点独立下载 ns-3 源码；本仓库没有打包整个 ns-3 库。
- ns-3.43 的许可证见其官方 [LICENSE](https://github.com/nsnam/ns-3-dev-git/blob/ns-3.43/LICENSE)。使用和分发第三方源码时应保留其原有版权与许可标记。
- 本项目的 `ns3/ce4.cc` 是教学场景及控制规则执行代码，调用 ns-3 协议栈、BridgeNetDevice、队列和统计接口。课堂中的 VLAN 冲突为接入过滤等效模型；控制器为离线确定性重放，没有实现 OpenFlow。

## Python 依赖

本仓库引用而不内置以下项目的完整源码。它们分别遵守自身的许可证与版权说明：

- [scikit-learn](https://scikit-learn.org/)：决策树、模型评价。
- [NumPy](https://numpy.org/)、[pandas](https://pandas.pydata.org/)：数值与表格数据处理。
- [joblib](https://joblib.readthedocs.io/)：保存与加载本实验模型。
- [Matplotlib](https://matplotlib.org/)：生成实验图表。

## 教学数据与插图

`data/train.csv`、`data/test.csv` 来自本项目 ns-3 受控故障仿真，运行编号已经匿名化；数据不是从真实校园或生产网络采集，也不是 NIKA、InSDN 等第三方数据集的原始文件。数据来源、训练/测试分组与校验摘要见 `data/manifest.json`。

网络拓扑图和类图由本项目根据实际实现绘制。教程中的上游文档链接是学习参考，不代表这些项目为本实验结果背书。

学生仅补全 `StudentDecisionTreeTrainer.fit()`，模型训练答案、已训练模型、教师验收结果及服务访问凭据均不属于本公开仓库。
