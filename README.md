# 决策树网络故障诊断教学实验

完整实验涉及网络仿真、故障注入、数据、模型训练和控制等多个环节。考虑本科课堂时间，教师将网络、数据和运行接口以公开源码提供，学生下载后可以直接运行，并按需阅读或扩展。

课堂编程集中在 **`student/train_model.py` 的 `StudentDecisionTreeTrainer.fit()`**。学生需要理解参数、训练故障分类决策树、评价分类结果、解释树规则，再把本人模型交给已有接口，在新仿真中观察诊断与控制效果。

适合已学习 Python 和计算机网络基础的本科生，课堂建议 2–4 学时；个人首次安装环境应另行准备。

## 下载代码

仓库地址：https://github.com/Chong-H/ce-simulation-student-lab

```bash
git clone https://github.com/Chong-H/ce-simulation-student-lab.git
cd ce-simulation-student-lab
```

也可以在 GitHub 页面点击 **Code → Download ZIP**。解压后进入包含 `train.py`、`simulate.py` 和 `environment.yml` 的目录。以下命令均在这个仓库根目录执行。

## 课堂快速开始

教师已部署 Linux 虚拟机时执行：

```bash
conda activate ce4-ns3
python check_environment.py
```

完成唯一的 `fit()` 方法后运行：

```bash
python train.py
python simulate.py --model outputs/student_model.joblib
```

未完成方法时，训练入口会明确提示尚未实现。个人 Ubuntu 首次部署，请先阅读[完整指导书的环境准备部分](docs/学生实验指导书.md#3-准备运行环境)。

## 文件分工

| 位置 | 教师提供的内容 | 学生操作 |
|---|---|---|
| `student/train_model.py` | 训练器模板与接口 | **只完成 `fit()`** |
| `data/` | 已分开的固定训练、测试数据 | 读取，不重新生成或拆分 |
| `labkit/` | 数据、模型、控制器和仿真接口 | 通过公开方法调用 |
| `ns3/` | 网络、五类故障、控制动作和构建脚本 | 个人首次部署时构建 |
| `train.py`、`simulate.py` | 训练、评价、模型接入和绘图入口 | 直接运行 |
| `outputs/` | 本人模型与运行结果 | 程序生成 |

![教师接口与学生实现](docs/类图.png)

继承只用于训练接口，其余类通过组合协作。学生模型学习故障类别；识别拥塞后，由教师控制器执行已经给定的窗口目标与优先级规则。

## 指导材料与提交

- [完整学生指导书](docs/学生实验指导书.md)：下载、部署、OOP 类图、训练、预测、仿真及分析。
- [PDF 阅读版](docs/学生实验指导书.pdf) 与 [Word 可编辑版](docs/学生实验指导书.docx)。
- [数据与接口说明](docs/数据与接口说明.md)：13 个特征、6 类标签及公开方法。
- [实验报告模板](docs/实验报告模板.md)：填写本人参数、评价和仿真结果。

提交完成后的训练器、本人模型、评价文件、仿真输出和填写后的报告。至少解释一条树规则，同时观察业务流与背景流。不以预设准确率或固定性能提升作为唯一验收条件。

完成训练方法后，可选运行全部接口测试：

```bash
python -m unittest discover -s tests -v
```

空模板的学生模型测试会失败，这是练习尚未完成的提示；不要通过修改测试来绕过任务。发放状态保留待完成模板和空 `outputs`，不提供教师参考答案或已训练模型。

仓库 CI 只检查教师框架的 15 项契约；CI 通过表示框架自检正常，不表示学生任务已经完成。学生实现 `fit()` 后，应运行上面的完整测试并提交本人结果。

## 许可与来源

本项目采用 **GPL-2.0-only**，见 [LICENSE](LICENSE) 和 [NOTICE.md](NOTICE.md)。第三方依赖保留各自的许可证，使用与再分发时应遵守相应条款。
