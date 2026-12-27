# RoundMind 推断与预测：文献与方法清单

目标：从多个方面尽可能推断出信息（粗粒度即可），同时提高预测率、不增加幻觉。核心原则：所有推断都输出概率分布 + 样本数 + 校准记录，不输出确定性断言。幻觉就是说了数据不支持的话，防幻觉靠口径纪律。

## 一、防幻觉的地基

1. Brier (1950), Verification of forecasts expressed in terms of probability。概率预测评分标准，每个推断用 Brier / log loss 在留出集评分。
2. Gneiting & Raftery (2007), Strictly proper scoring rules。只有报真实信念时期望分数最优，这是“不许吹”的数学保证。
3. Guo et al. (2017), On calibration of modern neural networks。模型普遍过度自信，概率先校准再展示。
4. Angelopoulos & Bates (2023), A gentle introduction to conformal prediction。给预测集合而非单点，带覆盖率保证：“敌方在 A/B 之一（90% 集合）”比“敌方在 A”诚实。
5. Vovk, Gammerman & Shafer (2005), Algorithmic Learning in a Random World。共形预测原著，小样本有效。
6. Pearl (2009), Causality。区分观察、干预、反事实；对比是观察层，不能混说成反事实。

## 二、信息推断的引擎

7. Kaelbling, Littman & Cassandra (1998), Planning and acting in partially observable stochastic domains。POMDP：信息边界 = 信念状态。
8. Thrun, Burgard & Fox (2005), Probabilistic Robotics。贝叶斯滤波、粒子滤波、占用栅格：五人视野地图、声音更新敌方位置后验。
9. Cover & Thomas (2006), Elements of Information Theory。熵做难度评分，互信息算观测价值。
10. Hawkes (1971), Spectra of self-exciting point processes。道具/击杀事件聚集分析，先证明超出随机基线。

## 三、局面预测

11. Sutton & Barto (2018), Reinforcement Learning。MDP、价值函数、信用分配（补枪/拉枪线归因）。
12. Elo (1978), The Rating of Chessplayers。强度先验，样本少向均值收缩。
13. Cox (1972), Regression models and life-tables。生存分析：残局存活、首杀时间、对枪风险率。
14. Hastie, Tibshirani & Friedman (2009), The Elements of Statistical Learning。逻辑回归、正则化、交叉验证、防过拟合。
15. Gelman et al. (2013), Bayesian Data Analysis。分层模型与部分池化，小样本收缩。

## 四、可以推断的信息清单（粗粒度）

每条输出分布 + n + 校准分数：敌方人数分布、敌方区域分布、进攻方向概率、经济状态转移、道具剩余量、路线条件分布、回合胜率、残局胜率基线、对枪胜率因素、补枪及时率与拉枪线价值、决策难度（熵）、信息价值（互信息）。

## 五、验证纪律

按比赛划分训练/测试，绝不按回合随机划分。每个推断上线前在留出集报告 Brier / log loss / 覆盖率，打不过历史频率基线的不上线。概率展示带 n，n 太小只显示计数。定期复查校准曲线。
