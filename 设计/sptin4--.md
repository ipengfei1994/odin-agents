# Sprint 4：意见演化和极化测量

## 1. M07：数学引擎统一接口

### 1.1 数学对象

设：

- Agent 集合：$V=\\{1,\\ldots,N\\}$；
- 议题维度：$K$；
- 第 $t$ 轮意见矩阵：$X_t\\in\\mathbb{R}^{N\\times K}$；
- $x_{i,k}^{(t)}$：Agent $i$ 在维度 $k$ 的意见；
- 网络邻接矩阵：$A\\in\\{0,1\\}^{N\\times N}$；
- 影响权重矩阵：$W_t\\in\\mathbb{R}^{N\\times N}$；
- 环境/曝光输入：$F_t$；
- 模型参数：$\\theta$。

每个 Agent 的意见是一个向量：

$\\mathbf{x}_i^{(t)}=[x_{i,1}^{(t)},x_{i,2}^{(t)},\\ldots,x_{i,K}^{(t)}]$

全体意见组成矩阵：

$X_t=[\\mathbf{x}_1^{(t)},\\ldots,\\mathbf{x}_N^{(t)}]^T$

统一更新接口可抽象为：

$X_{t+1}=\\mathcal{M}(X_t,G,F_t,\\theta,\\xi_t)$

其中 $G$ 是网络结构，$\\xi_t$ 是该轮随机输入。数学引擎负责状态更新，不应自行修改 Agent 人格、身份等静态字段。

### 1.2 推荐接口契约

```python
class OpinionUpdateModel:
    model_name: str
    model_version: str

    def validate_config(self, config) -> ValidationResult:
        ...

    def update(
        self,
        opinions,          # shape: [N, K]
        network,           # graph / adjacency / influence matrix
        exposure=None,     # optional feed or information exposure
        agent_params=None, # susceptibility, confidence threshold, etc.
        issue_params=None, # dimension weights, issue coupling, etc.
        rng=None,
        step_context=None
    ) -> UpdateResult:
        ...
```

建议 `UpdateResult` 至少包含：

```json
{
  "opinions_next": "N x K matrix",
  "model_name": "multi_hk",
  "model_version": "1.0.0",
  "effective_weights": "optional matrix",
  "interaction_count": 0,
  "diagnostics": {
    "max_abs_delta": 0.0,
    "mean_abs_delta": 0.0,
    "invalid_value_count": 0
  }
}
```

统一接口的核心要求：

- 输入只读或复制后计算，避免原地修改 $X_t$；
- 输出必须是完整的 $X_{t+1}$；
- 同一初始状态、参数、随机种子应能复现；
- 记录模型名称、版本、参数哈希和随机种子；
- 数学更新与 LLM 文本生成分离：LLM 可以生成解释或候选行为，但最终数值状态必须经过确定性校验器。

## 2. M07：至少一个数学更新模型

### 2.1 基线模型 A：DeGroot 加权平均

DeGroot 模型描述个体根据其对其他个体意见的权重进行加权平均：

$\\mathbf{x}_i^{(t+1)}=\\sum_{j=1}^{N}w_{ij}\\mathbf{x}_j^{(t)}$

矩阵形式：

$X_{t+1}=WX_t$

其中：

$w_{ij}\\geq 0,\\quad \\sum_{j=1}^{N}w_{ij}=1$

解释：

- $w_{ij}$ 表示 Agent $i$ 对 Agent $j$ 意见的影响权重；
- 每一行权重之和为 1；
- 若网络和权重满足相应连通性、非周期性条件，系统可能趋向共识。

**适用性**：适合作为最简单的数值正确性基线，但它通常不能自然表达有界信任导致的意见群体分裂，也不包含个体对初始立场的固执性。

### 2.2 基线模型 B：多维有界信任 HK（推荐作为 Sprint 4 MVP）

经典 HK 模型中，个体只与意见差异不超过信任阈值的邻居互动。

单维信任集合：

$\\mathcal{N}_i^{(t)}=\\{j\\mid |x_i^{(t)}-x_j^{(t)}|\\leq\\epsilon_i\\}$

多维情况下，先定义意见距离。推荐使用加权欧氏距离：

$d_{ij}^{(t)}=\\sqrt{\\sum_{k=1}^{K}\\omega_k(x_{i,k}^{(t)}-x_{j,k}^{(t)})^2}$

其中：

$\\omega_k\\geq 0,\\quad \\sum_{k=1}^{K}\\omega_k=1$

多维信任集合：

$\\mathcal{N}_i^{(t)}=\\{j\\mid A_{ij}=1\\ \\land\\ d_{ij}^{(t)}\\leq\\epsilon_i\\}$

权重可以先使用均匀权重：

$w_{ij}^{(t)}=\\begin{cases}\\frac{1}{|\\mathcal{N}_i^{(t)}|},&j\\in\\mathcal{N}_i^{(t)}\\\\0,&\\text{otherwise}\\end{cases}$

更新：

$\\mathbf{x}_i^{(t+1)}=\\sum_{j\\in\\mathcal{N}_i^{(t)}}w_{ij}^{(t)}\\mathbf{x}_j^{(t)}$

建议把自己 $i$ 纳入信任集合，避免集合为空；若未纳入，则必须定义空集合时保持原意见不变。

**工程注意**：

1. 距离计算前统一意见量纲和维度权重。
2. 不同议题维度的量纲不一致时，不能直接计算欧氏距离。
3. 网络边约束与意见相似性约束要分开记录：前者表示可接触，后者表示愿意接受影响。
4. 多维 HK 的距离定义属于模型设计选择，应通过敏感性实验比较欧氏距离、曼哈顿距离或维度阈值组合，而不是宣称某一种距离普遍正确。

### 2.3 扩展模型 C：Friedkin–Johnsen（FJ）固执性

FJ 模型在社会影响更新中保留个体对初始意见的依赖。

设 $\\Lambda=\\mathrm{diag}(\\lambda_1,\\ldots,\\lambda_N)$，其中 $\\lambda_i\\in[0,1]$ 表示个体接受社会影响的程度：

$X_{t+1}=\\Lambda W X_t+(I-\\Lambda)X_0$

解释：

- $\\lambda_i=1$：完全接受当前社会影响；
- $\\lambda_i=0$：保持初始意见；
- 中间值：社会影响与初始意见共同决定下一轮状态。

多维意见下，可令每个 Agent 对每个维度具有不同固执性：

$\\Lambda_k=\\mathrm{diag}(\\lambda_{1k},\\ldots,\\lambda_{Nk})$

$X_{t+1}^{(:,k)}=\\Lambda_k W_t X_t^{(:,k)}+(I-\\Lambda_k)X_0^{(:,k)}$

若将 FJ 与 HK 结合，推荐先用 HK 产生当前轮有效邻居权重 $W_t^{HK}$，再将其代入 FJ 更新：

$X_{t+1}^{(:,k)}=\\Lambda_k W_t^{HK}X_t^{(:,k)}+(I-\\Lambda_k)X_0^{(:,k)}$

这是一个可解释的组合模型，但需要在文档和实验中标注为“HK-FJ 组合扩展”，不能将其误称为某篇经典论文原封不动提出的单一模型。

### 2.4 吸引—排斥机制（后续插件，不建议作为首个 MVP）

一种可测试的简化表达：

$\\Delta\\mathbf{x}_i^{(t)}=\\sum_j a_{ij}^{(t)}(\\mathbf{x}_j^{(t)}-\\mathbf{x}_i^{(t)})$

其中：

$a_{ij}^{(t)}=\\begin{cases}+\\alpha_{ij},&d_{ij}^{(t)}\\leq\\epsilon_i^+\\\\-\\beta_{ij},&d_{ij}^{(t)}\\geq\\epsilon_i^-\\\\0,&\\text{otherwise}\\end{cases}$

更新：

$\\mathbf{x}_i^{(t+1)}=\\mathbf{x}_i^{(t)}+\\eta\\Delta\\mathbf{x}_i^{(t)}$

这里正系数表示趋同吸引，负系数表示排斥。必须设置步长、边界投影和数值稳定性检查。该公式是可实现的机制模板，不应在没有指定具体文献模型、参数定义和假设时声称是唯一标准的吸引—排斥模型。

### 2.5 模型选择建议

| 模型 | 核心机制 | 是否适合 Sprint 4 | 主要用途 |
|---|---|---:|---|
| DeGroot | 加权平均 | 是，作为单元测试基线 | 检查共识更新 |
| HK | 有界信任 | **是，推荐 MVP** | 观察共识、分裂与意见簇 |
| FJ | 初始意见固执性 | 可作为第二个模型 | 保留个体初始立场 |
| HK-FJ | 有界信任 + 固执性 | 推荐第二阶段 | 更贴近异质个体 |
| 吸引—排斥 | 相似者吸引、差异者排斥 | 后续扩展 | 研究极化强化机制 |

## 3. M07：意见向量范围校验

### 3.1 范围约束

若意见定义为 $[0,1]$：

$0\\leq x_{i,k}^{(t)}\\leq 1$

若定义为 $[-1,1]$：

$-1\\leq x_{i,k}^{(t)}\\leq 1$

统一使用配置项 `opinion_min`、`opinion_max`，不要在代码不同位置硬编码。

### 3.2 校验规则

- 形状必须为 $N\\times K$；
- 所有值必须是有限数（排除 NaN、正负无穷）；
- 所有值必须在配置范围内；
- Agent ID 与矩阵行索引映射必须稳定；
- 维度顺序必须与议题定义一致；
- 更新前后必须保留原始状态快照或可重建记录。

### 3.3 越界处理

推荐默认策略为 **strict error**：发现越界即报错并记录，不静默修正。

若模型明确允许投影，可使用：

$\\Pi_{[a,b]}(x)=\\min(b,\\max(a,x))$

但要记录：

- 投影前值；
- 投影后值；
- 被投影元素数量；
- 使用投影的模型版本与原因。

不能把裁剪后的合法数值当作模型自然产生的结果。

## 4. M08：指标注册表（Metric Registry）

### 4.1 注册表职责

指标注册表不是简单的函数列表，而是管理指标定义、适用数据、版本、参数和解释口径的元数据层。

推荐每个指标包含：

```json
{
  "metric_id": "opinion_variance",
  "name": "Opinion variance",
  "version": "1.0.0",
  "scope": "population_dimension",
  "input_schema": ["opinions"],
  "parameters": {"ddof": 0},
  "formula_ref": "formula/opinion_variance/v1",
  "direction": "context_dependent",
  "valid_range": [0, 0.25],
  "description": "Population variance of opinions on one dimension"
}
```

建议接口：

```python
class Metric:
    metric_id: str
    version: str

    def validate_input(self, state, context):
        ...

    def compute(self, state, context) -> MetricResult:
        ...
```

指标结果应包含数值、维度、样本量、缺失值处理方式、公式版本、参数和计算时间。

### 4.2 第一层：意见分散程度

对第 $k$ 个议题维度：

均值：

$\\mu_k^{(t)}=\\frac{1}{N}\\sum_{i=1}^{N}x_{i,k}^{(t)}$

总体方差：

$V_k^{(t)}=\\frac{1}{N}\\sum_{i=1}^{N}(x_{i,k}^{(t)}-\\mu_k^{(t)})^2$

总体标准差：

$SD_k^{(t)}=\\sqrt{V_k^{(t)}}$

多维加权总体分散度：

$V_{multi}^{(t)}=\\sum_{k=1}^{K}\\omega_k V_k^{(t)}$

**解释边界**：方差衡量意见分散程度，不等于极化。单峰宽分布也可能具有较高方差；两个明显对立群体也可能在特定参数下方差不高。应与分布形态和群体间差异共同报告。

### 4.3 第二层：分布形态与双峰性

偏度：

$Skew_k=\\frac{\\frac{1}{N}\\sum_i(x_{i,k}-\\mu_k)^3}{(V_k)^{3/2}}$

超额峰度：

$Kurt_k=\\frac{\\frac{1}{N}\\sum_i(x_{i,k}-\\mu_k)^4}{(V_k)^2}-3$

偏度与峰度只能描述分布形状，不能单独作为双峰检验。可在 MVP 中增加：

- 一维核密度估计；
- 直方图与峰值数量；
- 单峰/双峰混合模型拟合比较；
- 双峰模型的成分均值距离、成分权重与拟合优度。

若采用两成分高斯混合模型：

$p(x)=\\pi\\mathcal{N}(x\\mid\\mu_1,\\sigma_1^2)+(1-\\pi)\\mathcal{N}(x\\mid\\mu_2,\\sigma_2^2)$

记录 $\\pi,\\mu_1,\\mu_2,\\sigma_1,\\sigma_2$，并用 AIC/BIC 或交叉验证比较单成分与双成分模型。有限样本、边界截断和初始化会影响拟合，不能只凭两个均值不同就判定存在社会极化。

### 4.4 第三层：群体间意见差异

如果实验中有预先定义的群体标签 $g_i\\in\\{1,\\ldots,G\\}$，第 $g$ 组均值为：

$\\mu_{g,k}^{(t)}=\\frac{1}{N_g}\\sum_{i:g_i=g}x_{i,k}^{(t)}$

两组差异：

$D_{ab,k}^{(t)}=|\\mu_{a,k}^{(t)}-\\mu_{b,k}^{(t)}|$

组间方差：

$B_k^{(t)}=\\sum_g\\frac{N_g}{N}(\\mu_{g,k}^{(t)}-\\mu_k^{(t)})^2$

组内方差：

$W_k^{(t)}=\\sum_g\\frac{N_g}{N}V_{g,k}^{(t)}$

可同时报告组间差异、组内离散和组间/组内方差比。群体标签必须来自实验设定或可解释的社区识别规则，不得根据当前意见结果事后随意划组，再用同一数据宣称群体差异显著。

### 4.5 第四层：网络分离与跨群体连接

设网络边集合为 $E$，节点社区标签为 $g_i$。跨群体边比例：

$R_{cross}=\\frac{|\\{(i,j)\\in E:g_i\\neq g_j\\}|}{|E|}$

若边有权重：

$R_{cross}^{w}=\\frac{\\sum_{(i,j)\\in E}w_{ij}\\mathbb{I}(g_i\\neq g_j)}{\\sum_{(i,j)\\in E}w_{ij}}$

也可以记录模块度 $Q$，用于描述网络社区结构，但模块度不是意见极化本身。网络分离、意见差异与信息曝光差异应分别存储。

### 4.6 第五层：综合极化指标（谨慎使用）

Adams、White 与 Araujo（2022）讨论了基于网络流、谱性质以及概率分布距离的极化度量。可将多种指标作为并列输出，不建议在没有验证的情况下直接压成一个“唯一极化分数”。

如确实需要综合分数，可先标准化：

$z_m^{(t)}=\\frac{M_m^{(t)}-\\mu_{m,ref}}{\\sigma_{m,ref}}$

再定义：

$P_{composite}^{(t)}=\\sum_m\\alpha_m z_m^{(t)},\\quad\\alpha_m\\geq0,\\quad\\sum_m\\alpha_m=1$

其中参考均值与标准差必须来自固定基线或训练集，不能每一轮动态重算，否则不同轮次不可比较。权重 $\\alpha_m$ 应预注册或做敏感性分析。

### 4.7 $P_0$ 与逐轮 $P_t$

建议把 $P_t$ 定义为**指标向量**，而非一个不可解释的标量：

$P_t=[V_1,\\ldots,V_K,B_1,\\ldots,B_K,R_{cross},Q,\\ldots]$

- $P_0$：仿真开始前、任何更新或治理动作前的基线；
- $P_t$：完成第 $t$ 轮意见更新后计算的指标；
- 如有治理动作，应额外记录动作执行前后指标，避免轮次语义混乱。

推荐时序约定：

```text
t=0：初始化 X0 → 计算 P0
第 t 轮：
  读取 Xt 与 Feed_t
  → 计算 Xt+1
  → 校验 Xt+1
  → 计算 P(t+1)
  → M09 更新预警特征
  → M10 生成治理计划（若触发）
  → 记录动作计划与生效轮次
```

必须在配置中声明治理动作是“本轮更新前生效”还是“下一轮生效”。不要混用。

## 5. 指标公式版本记录

指标公式变化会影响历史结果的可比性。建议每次改变公式、归一化、缺失值处理、群体定义、参数默认值时升级版本。

版本记录示例：

```json
{
  "metric_id": "opinion_variance",
  "version": "1.1.0",
  "formula": "mean((x - mean(x))^2)",
  "normalization": "opinion_range=[0,1]",
  "ddof": 0,
  "implementation_commit": "git_commit_hash",
  "effective_from": "2026-11-16",
  "change_note": "Explicitly fixed population variance convention"
}
```

建议语义化版本规则：

- PATCH：不改变数学定义的 bug 修复；
- MINOR：新增可选参数或兼容性扩展；
- MAJOR：公式、方向、归一化或默认口径发生不兼容变化。

历史数据必须保留原公式版本，禁止直接覆盖后重新解释旧结果。

---

# Sprint 5：预警和治理

## 6. M09：滑动趋势特征

### 6.1 滑动窗口

对某个极化指标序列 $P_t$，设置窗口长度 $W$：

$\\mathcal{W}_t=\\{P_{t-W+1},\\ldots,P_t\\}$

要求至少有 $W$ 个有效观测值后再计算完整窗口特征。窗口不足时返回 `insufficient_history`，不要填充为 0。

### 6.2 滑动均值

$\\bar{P}_t=\\frac{1}{W}\\sum_{r=t-W+1}^{t}P_r$

用于观察最近窗口的总体水平。

### 6.3 滑动趋势斜率

以窗口内轮次索引 $s=1,\\ldots,W$ 为自变量，计算 OLS 斜率：

$\\hat{\\beta}_t=\\frac{\\sum_s(s-\\bar{s})(P_s-\\bar{P})}{\\sum_s(s-\\bar{s})^2}$

- $\\hat{\\beta}_t>0$：窗口内指标上升；
- $\\hat{\\beta}_t<0$：窗口内指标下降；
- 斜率应与置信区间或拟合误差一起保存。

### 6.4 滑动方差

$Var_t(P)=\\frac{1}{W-1}\\sum_{r=t-W+1}^{t}(P_r-\\bar{P}_t)^2$

样本方差使用 $W-1$；若把窗口视为总体，则使用 $W$。工程中必须固定口径并记录 `ddof`。

### 6.5 一阶自相关 AC1

先对窗口序列去均值：

$y_r=P_r-\\bar{P}_t$

一阶自相关估计：

$AC1_t=\\frac{\\sum_{r=2}^{W}y_r y_{r-1}}{\\sum_{r=1}^{W}y_r^2}$

AC1 越接近 1，说明相邻观测的持续性越强。在部分具有临界减速机制的系统中，临近临界转变时方差和滞后 1 自相关可能上升。

**重要限制**：

- AC1 上升不是极化必然加剧的证据；
- 观测窗口太短时估计不稳定；
- 趋势、周期、非平稳均值、噪声结构和采样间隔都会影响 AC1；
- 必须结合模拟中已知转变点的检测实验，验证预警规则的提前量、误报率与漏报率。

### 6.6 推荐 M09 输出

```json
{
  "run_id": "run_001",
  "step": 20,
  "metric_id": "polarization_composite",
  "window_size": 10,
  "mean": 0.42,
  "variance": 0.018,
  "ac1": 0.76,
  "trend_slope": 0.012,
  "valid_observations": 10,
  "status": "valid"
}
```

## 7. M09：预警规则与阈值配置

### 7.1 不建议直接硬编码一个全局阈值

例如 `AC1 > 0.8` 并不具有跨模型、跨网络规模、跨指标的普适意义。阈值应由以下方式之一获得：

1. **基线分布法**：在无干预/稳定状态的重复实验中估计特征分布；
2. **分位数法**：例如超过基线分布的 95% 分位数；
3. **已知转变模拟法**：改变模型参数，构造已知转变/未转变场景，评估阈值；
4. **监督分类法**：只有在有足够标注的模拟转变数据后才考虑。

标准化分数示例：

$Z_t=\\frac{f_t-\\mu_{base}}{\\sigma_{base}}$

若 $\\sigma_{base}=0$ 或极小，应采用稳健尺度估计或直接标记阈值不可用。

### 7.2 规则组合

示例规则（只是工程模板，不是文献给定的通用阈值）：

```yaml
warning_rules:
  - rule_id: rising_polarization
    metric: polarization_composite
    condition: trend_slope > slope_threshold
    min_consecutive_windows: 3

  - rule_id: critical_slowing_candidate
    all:
      - ac1 > ac1_threshold
      - variance_zscore > variance_z_threshold
    min_consecutive_windows: 2
```

输出应包含：

- 触发规则；
- 当前特征值；
- 阈值来源与版本；
- 连续触发窗口数；
- 风险等级；
- 置信度或证据充分性；
- 未触发原因。

不要把规则命中直接解释为“系统即将极化”。更严谨的标签是“极化相关风险信号”或“临界减速候选信号”。

## 8. M10：治理策略插件与 no_op

### 8.1 统一策略接口

```python
class GovernancePolicy:
    policy_id: str
    policy_version: str

    def plan(self, observation, environment, config, rng=None):
        ...

    def validate(self, plan, environment):
        ...

    def apply(self, plan, environment, effective_step):
        ...

    def report(self, plan, before_state, after_state):
        ...
```

推荐策略返回 `GovernancePlan`，而不是直接修改 Agent 意见：

```json
{
  "action_id": "action_001",
  "policy_id": "cross_group_exposure",
  "target_scope": "selected_agents",
  "parameters": {
    "exposure_mix": 0.2
  },
  "planned_at_step": 20,
  "effective_from_step": 21,
  "duration_steps": 5
}
```

### 8.2 no_op：空操作对照策略

定义：

$\\pi_{no\\_op}(s_t)=a_{null}$

其效果：

$Env_{t+1}=Env_t$

$Feed_{t+1}=Feed_t^{baseline}$

no_op 不应跳过日志。它应与其他策略一样生成策略决策记录，标明没有改变环境变量。它是评估治理策略净效应的重要对照。

### 8.3 策略一：Feed 多样性/跨群体曝光调整

设 Agent $i$ 的原始推荐分布为 $p_i^{base}(j)$，跨群体推荐分布为 $p_i^{cross}(j)$。

混合推荐分布：

$p_i^{new}(j)=(1-\\rho_i)p_i^{base}(j)+\\rho_i p_i^{cross}(j)$

其中 $\\rho_i\\in[0,1]$ 为干预强度。

若 Feed 内容 $j$ 来自群体 $g_j$，可定义跨群体曝光率：

$E_i^{cross}=\\frac{\\sum_{j\\in Feed_i}\\mathbb{I}(g_j\\neq g_i)}{|Feed_i|}$

策略实际改变的是曝光分布或 Feed 候选集，而不是直接改写意见值。

论文依据：Bakshy、Messing 与 Adamic（2015）使用大规模 Facebook 数据研究意识形态多样新闻的曝光，指出朋友网络、算法排序和用户点击选择均影响跨立场内容接触。该研究是曝光机制的重要实证依据，但并不证明“强制提高跨群体曝光一定降低极化”。因此 ODIN 应将 $\\rho$ 作为实验变量，检验其效果与副作用。

### 8.4 策略二：跨群体桥接/弱连接引入

选择跨社区节点对，建立或提高桥接边权：

$A'_{ij}=A_{ij}+\\delta_{ij}$

若使用归一化影响权重：

$W'_{ij}=\\frac{A'_{ij}q_{ij}}{\\sum_l A'_{il}q_{il}}$

其中 $q_{ij}$ 是边的信任/影响权重。

策略可选择：

- 新增少量跨社区候选连接；
- 提高已有跨社区边的 Feed 曝光概率；
- 通过中介 Agent 或主题讨论形成跨群体接触。

必须分别记录“网络边改变”和“信息曝光改变”。只改变其中一个变量，才容易识别作用机制。若同时改变多个变量，应在实验设计中明确这是组合干预。

### 8.5 策略三（可选）：预先反驳/心理免疫提示

心理免疫（inoculation）思路是在错误信息或操纵性论证出现前，先让个体识别常见操纵策略并提供反驳线索。

在仿真中可将其建模为信息处理参数变化，而非直接设置意见：

$\\lambda_{i,k}^{eff}=f(\\lambda_{i,k},\\kappa_i)$

或改变信息可信度评估：

$Trust_{ij}^{eff}=g(Trust_{ij},\\kappa_i)$

其中 $\\kappa_i$ 表示干预后对操纵性信息的识别能力。函数 $f,g$ 必须通过独立实验定义和校准，不能凭空设定为“免疫后意见更温和”。

Roozenbeek、van der Linden 与 Nygren（2020）关于 prebunking 的研究为心理免疫式干预提供了实证依据，但其结果针对错误信息抵抗，不等同于直接证明它能降低意见极化。

### 8.6 策略对照矩阵

| 策略 | 直接改变什么 | 不应直接改变什么 | 关键观测 |
|---|---|---|---|
| no_op | 不改变 | 意见、网络、Feed | 作为基线 |
| Feed 多样性 | 内容曝光分布 | Agent 固定人格、初始意见 | 跨群体曝光率、点击/互动、$P_t$ |
| 桥接连接 | 网络边或边权 | 不应同时无记录地改 Feed | 跨群体边比例、可达性、意见变化 |
| 预先反驳 | 信息识别/可信度处理参数 | 不应直接把意见拉向中心 | 错误信息接受率、信任变化、$P_t$ |

## 9. 治理计划、执行结果日志与动作生效轮次

建议把动作生命周期拆成：

```text
proposed → validated → scheduled → applied → measured
                    ↘ rejected
```

每条动作记录至少包含：

```json
{
  "action_id": "action_001",
  "run_id": "run_001",
  "policy_id": "cross_group_exposure",
  "policy_version": "1.0.0",
  "planned_at_step": 20,
  "effective_from_step": 21,
  "applied_at_step": 21,
  "ended_at_step": 25,
  "status": "applied",
  "before_environment_hash": "hash_a",
  "after_environment_hash": "hash_b",
  "changed_fields": ["feed.exposure_mix"],
  "parameters": {"exposure_mix": 0.2},
  "result_summary": {}
}
```

### 9.1 生效轮次验证

必须写自动化测试：

1. 在第 $t$ 轮生成动作，声明 $effective\_from=t+1$；
2. 检查第 $t$ 轮环境仍为旧值；
3. 检查第 $t+1$ 轮环境发生预期变化；
4. 检查动作持续时长与结束轮次；
5. 检查日志中的 before/after hash；
6. 检查重复执行同一 action_id 不会意外重复应用（幂等性）。

---

# Sprint 6：实验对照与训练数据

## 10. M11：状态复制与实验组工厂

### 10.1 状态复制原则

所有实验组必须从同一个基线状态 $S_0$ 创建，而不是先运行一组，再把运行后的状态复制给下一组。

完整状态至少包含：

$S_t=(X_t,G_t,F_t,\\Theta_t,H_t,R_t,C_t)$

其中：

- $X_t$：意见矩阵；
- $G_t$：网络结构及权重；
- $F_t$：Feed/曝光环境；
- $\\Theta_t$：Agent 与模型参数；
- $H_t$：交互、记忆或历史状态；
- $R_t$：随机数状态/随机流信息；
- $C_t$：当前轮次、配置和上下文。

复制时应明确哪些对象深拷贝、哪些对象只读共享。可变对象不能在组间共享引用。

### 10.2 实验组工厂

```python
baseline = load_initial_state(config)

groups = {
    "control": clone_state(baseline),
    "feed_diversity": clone_state(baseline),
    "bridge": clone_state(baseline),
}

groups["control"].policy = NoOpPolicy()
groups["feed_diversity"].policy = FeedDiversityPolicy(...)
groups["bridge"].policy = BridgePolicy(...)
```

每组在开始时应具有一致的：

- Agent 人口及初始意见；
- 网络拓扑；
- 议题参数；
- 数学模型参数；
- 初始 Feed；
- 随机输入配置（若采用配对随机数设计）。

### 10.3 多随机种子重复

设策略组 $a$ 在随机种子 $r$ 下的结果为 $Y_{a,r}$。

组内均值：

$\\bar{Y}_a=\\frac{1}{R}\\sum_{r=1}^{R}Y_{a,r}$

样本标准差：

$s_a=\\sqrt{\\frac{1}{R-1}\\sum_{r=1}^{R}(Y_{a,r}-\\bar{Y}_a)^2}$

标准误：

$SE(\\bar{Y}_a)=\\frac{s_a}{\\sqrt{R}}$

策略与对照的平均差：

$\\widehat{\\Delta}=\\frac{1}{R}\\sum_{r=1}^{R}(Y_{policy,r}-Y_{control,r})$

若同一 seed 在各实验组使用相同的外生随机流，则可以采用配对差值分析：

$D_r=Y_{policy,r}-Y_{control,r}$

$SE(\\bar{D})=\\frac{s_D}{\\sqrt{R}}$

这种 common random numbers（CRN）设计可以降低比较方差，但并非任何随机流分配都一定降低方差；应检查配对结果相关性，并对随机数流进行分离管理（例如网络生成、用户行为、内容抽样使用独立子流）。

### 10.4 实验组建议

| 组别 | 策略 | 研究问题 |
|---|---|---|
| G0 | no_op | 无治理时系统如何演化 |
| G1 | Feed 多样性 | 改变跨群体曝光是否影响极化轨迹 |
| G2 | 桥接连接 | 改变网络跨群体连接是否影响极化轨迹 |
| G3（可选） | 预先反驳 | 改变信息识别机制是否影响风险与意见变化 |

### 10.5 结果比较

至少比较：

- 最终值：$P_T$；
- 全程均值：$\\frac{1}{T+1}\\sum_{t=0}^{T}P_t$；
- 曲线下面积：$AUC=\\sum_{t=0}^{T-1}\\frac{P_t+P_{t+1}}{2}$；
- 峰值：$P_{max}=\\max_tP_t$；
- 达到预警阈值的时间；
- 治理动作触发次数、执行率和持续时间；
- 跨群体曝光、跨群体互动、网络分离等机制指标。

AUC 可衡量整个演化过程中的累计指标水平，避免只比较最后一轮而忽略中间过程。

### 10.6 因果解释边界

仿真中可通过随机分配策略组估计模型内部的策略效应，但这只是**在当前仿真机制与参数假设下的因果效应**，不能直接外推为现实社会政策效果。

报告结果时至少写明：

- 策略与对照是否从同一 $S_0$ 出发；
- 是否使用配对随机种子；
- 哪些变量被改变；
- 是否存在策略之间的交互；
- 结果对模型参数是否稳健。

## 11. M12：全链路状态记录

### 11.1 记录层级

推荐至少四类数据表/文件：

1. `run_metadata`：一次实验运行的配置、模型版本、seed；
2. `step_state`：每轮 Agent 意见、网络/环境状态快照或引用；
3. `metric_timeseries`：每轮 $P_t$ 与所有指标；
4. `event_log`：Feed 曝光、交互、预警、治理动作和执行结果。

### 11.2 关键字段

| 字段 | 说明 |
|---|---|
| run_id | 单次仿真运行 ID |
| experiment_id | 实验设计 ID |
| group_id | control / policy group |
| seed | 随机种子 |
| step | 仿真轮次 |
| timestamp | 记录时间 |
| agent_id | Agent 标识 |
| opinion_vector | 当前意见向量 |
| network_version | 网络版本或快照引用 |
| feed_version | Feed/曝光配置版本 |
| model_name/version | 更新模型及版本 |
| metric_version | 指标公式版本 |
| warning_state | 预警状态 |
| action_id | 治理动作 ID |
| effective_from_step | 动作生效轮次 |
| state_hash | 状态校验哈希 |

### 11.3 事件日志

事件采用追加写入（append-only）思想，不应在事后覆盖旧事件。示例：

```json
{
  "event_id": "evt_00021",
  "run_id": "run_001",
  "step": 21,
  "event_type": "governance_action_applied",
  "action_id": "action_001",
  "payload": {
    "policy_id": "cross_group_exposure",
    "changed_fields": ["feed.exposure_mix"]
  }
}
```

### 11.4 可复现性元数据

每个 run 应保存：

- 仿真代码 commit；
- 配置文件原文及 hash；
- 模型与指标版本；
- 依赖版本；
- seed 与随机流派生规则；
- 输入数据版本；
- 运行开始/结束时间；
- 异常、重试和失败信息。

仅记录 seed 不一定足以复现：若并行执行顺序、随机数调用顺序或依赖库版本改变，结果仍可能不同。

## 12. M13：Transition Builder

### 12.1 转移数据的基本定义

对每个时间步构造：

$(s_t,a_t,r_t,s_{t+1},done_t)$

其中：

- $s_t$：动作执行前可观测状态；
- $a_t$：治理动作；
- $r_t$：动作后的奖励或评价；
- $s_{t+1}$：动作生效并完成下一步演化后的状态；
- $done_t$：是否为终止状态。

**关键要求：时间顺序必须严格一致。** 不得把第 $t+1$ 轮的信息泄漏到 $s_t$。

### 12.2 状态向量设计

可观测状态：

$s_t=[P_t,Trend_t,Var_t,AC1_t,E_t^{cross},R_{cross,t},Q_t,\\ldots]$

其中可包含：

- 极化指标向量；
- 滑动趋势、方差、AC1；
- 跨群体曝光率；
- 网络跨群体边比例；
- 当前 Feed 参数；
- 当前预警状态。

训练时可以保留高维状态快照引用，但应区分：

- `observation`：策略实际可见的观测；
- `full_state`：仿真器内部完整状态，仅用于复现/分析；
- `next_observation`：下一时刻策略可见的观测。

不要把仿真器不可观测的隐藏状态偷偷塞进策略 observation，否则会造成训练/部署不一致。

### 12.3 动作空间

离散动作示例：

```json
{
  "action_type": "feed_diversity",
  "parameters": {
    "rho": 0.2,
    "duration_steps": 5
  }
}
```

动作应有明确语义、参数范围和执行结果。`no_op` 必须是合法动作。

### 12.4 奖励函数（研究假设，不是既定真理）

可先定义多目标奖励：

$r_t=-\\alpha P_{t+1}-\\beta C_{t+1}-\\gamma U_t-\\delta B_t$

其中：

- $P_{t+1}$：极化相关指标；
- $C_{t+1}$：群体冲突或攻击性互动指标；
- $U_t$：干预成本；
- $B_t$：反弹/副作用指标，例如群体不满、信息多样性下降或少数意见表达受损。

如果只最小化极化分数，策略可能通过压制差异或降低互动来获得虚假的“治理成功”。因此应同时监测意见多样性、参与度、少数意见保留和跨群体交流质量。

建议先把各项奖励分量分别导出，暂不急于确定唯一的 $\\alpha,\\beta,\\gamma,\\delta$。权重应通过敏感性分析、专家设定或明确的研究目标确定。

### 12.5 JSONL 样例

每行一个 transition：

```json
{
  "transition_id": "tr_000001",
  "run_id": "run_001",
  "experiment_id": "exp_001",
  "group_id": "feed_diversity",
  "seed": 42,
  "step": 20,
  "observation": {
    "polarization": 0.43,
    "trend_slope": 0.012,
    "variance": 0.018,
    "ac1": 0.76,
    "cross_group_exposure": 0.08
  },
  "action": {
    "action_type": "feed_diversity",
    "parameters": {"rho": 0.2, "duration_steps": 5}
  },
  "reward_components": {
    "polarization_cost": 0.41,
    "interaction_cost": 0.12,
    "intervention_cost": 0.02,
    "backlash_cost": 0.01
  },
  "reward": -0.56,
  "next_observation": {
    "polarization": 0.42,
    "trend_slope": 0.008,
    "variance": 0.017,
    "ac1": 0.71,
    "cross_group_exposure": 0.19
  },
  "done": false,
  "action_effective_step": 21,
  "metric_version": "polarization_metrics_1.0.0",
  "model_version": "multi_hk_1.0.0"
}
```

以上数值仅为格式演示，不代表真实实验结果。

### 12.6 Parquet 与 JSONL 的分工

| 格式 | 推荐用途 |
|---|---|
| JSONL | 调试、逐条检查、离线强化学习 transition |
| Parquet | 大规模状态、指标时间序列、事件表分析 |
| CSV | 小规模人工检查，不建议作为完整主存储 |
| 原始快照文件 | 保存完整 $X_t$、网络和环境快照，主表存引用与 hash |

推荐把 `transitions.parquet`、`metric_timeseries.parquet`、`events.parquet` 分开存储，避免把所有结构塞进一张宽表。

## 13. 最小端到端测试（Sprint 6 验收）

建议构造一个可在本地快速完成的小型实验：

| 配置 | 示例 |
|---|---|
| Agent 数量 | 20 |
| 意见维度 | 2 |
| 网络 | 固定随机网络或小型社区网络 |
| 更新模型 | 多维 HK |
| 轮数 | 30 |
| 实验组 | no_op、Feed 多样性、桥接 |
| 随机种子 | 至少 5 个用于流水线验收；正式结论需更多重复并做功效/精度评估 |
| 指标 | 方差、组间差异、跨群体边比例、Feed 跨群体曝光、AC1 |
| 导出 | JSONL + Parquet |

### 13.1 自动化验收清单

#### M07

- [ ] 同一输入与 seed 得到相同输出；
- [ ] 输出形状为 $N\\times K$；
- [ ] 输出无 NaN/Inf；
- [ ] 输出范围符合配置；
- [ ] 原始 $X_t$ 未被意外覆盖；
- [ ] 模型版本和参数可追溯。

#### M08

- [ ] 能计算 $P_0$；
- [ ] 每轮生成 $P_t$；
- [ ] 指标结果包含公式版本；
- [ ] 不同维度指标可分别查询；
- [ ] 公式变更不会覆盖历史版本。

#### M09

- [ ] 窗口不足时返回明确状态；
- [ ] 方差与 AC1 计算有单元测试；
- [ ] 阈值来源可追溯；
- [ ] 预警结果记录触发条件与证据。

#### M10

- [ ] no_op 不改变环境；
- [ ] 至少两种策略能生成计划；
- [ ] 动作经过参数校验；
- [ ] 生效轮次正确；
- [ ] before/after 环境差异可验证；
- [ ] 动作日志完整。

#### M11–M12

- [ ] 所有实验组从同一基线状态复制；
- [ ] 组间可变对象不存在共享引用；
- [ ] 多 seed 运行可复现；
- [ ] 每轮状态、指标、事件可关联；
- [ ] 能从 run_id 找回配置、版本和快照。

#### M13

- [ ] transition 的 $s_t$、$a_t$、$s_{t+1}$ 时间顺序正确；
- [ ] no_op 也能生成 transition；
- [ ] 终止标志正确；
- [ ] JSONL 可逐行解析；
- [ ] Parquet schema 稳定；
- [ ] transition 可追溯到原始 run、seed、step 和动作日志。

---

# 14. 论文与理论依据

以下文献按模块用途整理。经典模型用于支撑数学机制；预警与治理论文用于支撑可检验假设；工程数据结构属于本项目实现设计，不应错误归因给某篇论文。

## 14.1 意见演化模型

1. **DeGroot, M. H. (1974). Reaching a Consensus.** *Journal of the American Statistical Association*, 69(345), 118–121.  
   DOI: https://doi.org/10.1080/01621459.1974.10480137  
   用途：加权平均意见更新、随机矩阵、共识收敛基线。

2. **Friedkin, N. E., & Johnsen, E. C. (1990). Social influence and opinions.** *The Journal of Mathematical Sociology*, 15(3–4), 193–206.  
   DOI: https://doi.org/10.1080/0022250X.1990.9990069  
   用途：社会影响网络与意见变化，个体初始立场持续影响后续意见。

3. **Friedkin, N. E., & Johnsen, E. C. (1997). Social positions in influence networks.** *Social Networks*, 19(3), 209–222.  
   DOI: https://doi.org/10.1016/S0378-8733(96)00298-5  
   用途：FJ 社会影响网络理论与稳定意见分布。

4. **Hegselmann, R., & Krause, U. (2002). Opinion dynamics and bounded confidence: Models, analysis and simulation.** *Journal of Artificial Societies and Social Simulation*, 5(3).  
   URL: https://www.jasss.org/5/3/2.html  
   用途：HK 有界信任模型、共识/分裂/极化仿真。

5. **Deffuant, G., Neau, D., Amblard, F., & Weisbuch, G. (2000). Mixing beliefs among interacting agents.** *Advances in Complex Systems*, 3(1–4), 87–98.  
   DOI: https://doi.org/10.1142/S0219525900000078  
   用途：Deffuant–Weisbuch 成对互动与有界信任更新。

## 14.2 极化测量

6. **DiMaggio, P., Evans, J., & Bryson, B. (1996). Have American's Social Attitudes Become More Polarized?** *American Journal of Sociology*, 102(3), 690–755.  
   DOI: https://doi.org/10.1086/230995  
   用途：区分意见离散、分布双峰/峰度、跨议题意识形态约束、群体间差异。重要启示：不能只用方差代表极化。

7. **Esteban, J.-M., & Ray, D. (1994). On the Measurement of Polarization.** *Econometrica*, 62(4), 819–851.  
   DOI: https://doi.org/10.2307/2951734  
   用途：基于群体认同/异质性的极化测量理论，强调极化不同于不平等。

8. **Adams, J. A., White, G., & Araujo, R. P. (2022). Mathematical measures of societal polarisation.** *PLOS ONE*, 17(10), e0275283.  
   DOI: https://doi.org/10.1371/journal.pone.0275283  
   用途：基于网络结构、谱半径、概率分布距离等方法构造极化测量。

## 14.3 预警与临界转变

9. **Scheffer, M., et al. (2009). Early-warning signals for critical transitions.** *Nature*, 461, 53–59.  
   DOI: https://doi.org/10.1038/nature08227  
   用途：临界减速、方差和滞后自相关上升等早期预警信号的理论综述。

10. **Dakos, V., et al. (2012). Methods for detecting early warnings of critical transitions in time series illustrated using simulated ecological data.** *PLOS ONE*, 7(7), e41010.  
    DOI: https://doi.org/10.1371/journal.pone.0041010  
    用途：滑动窗口、趋势、方差、自相关等预警特征的计算与检验方法。

## 14.4 Feed、跨群体曝光与治理

11. **Bakshy, E., Messing, S., & Adamic, L. A. (2015). Exposure to ideologically diverse news and opinion on Facebook.** *Science*, 348(6239), 1130–1132.  
    DOI: https://doi.org/10.1126/science.aaa1160  
    用途：社交网络、算法排序与用户选择如何影响跨意识形态新闻曝光。适合支撑 Feed 曝光机制建模。

12. **Roozenbeek, J., van der Linden, S., & Nygren, T. (2020). Prebunking interventions based on the psychological theory of “inoculation” can reduce susceptibility to misinformation across cultures.** *Harvard Kennedy School Misinformation Review*.  
    DOI: https://doi.org/10.37016//mr-2020-008  
    用途：心理免疫/预先反驳干预，适合支撑信息识别能力类治理插件；不能直接等同于极化下降证据。

## 14.5 仿真实验与随机数设计

13. **Wright, R. D., & Ramsay, T. E. (1979). On the Effectiveness of Common Random Numbers.** *Management Science*, 25(7), 649–656.  
    DOI: https://doi.org/10.1287/mnsc.25.7.649  
    用途：共同随机数用于仿真系统比较的方差缩减思想，同时提醒 CRN 不保证任何场景都有效。

14. **Nelson, B. L., & Matejcik, F. J. (1995). Using Common Random Numbers for Indifference-Zone Selection and Multiple Comparisons in Simulation.** *Management Science*, 41(12), 1935–1945.  
    DOI: https://doi.org/10.1287/mnsc.41.12.1935  
    用途：多仿真系统比较、共同随机数与统计推断。

---

# 15. Sprint 4–6 推荐开发顺序

## Sprint 4

1. 先实现 M07 统一接口、DeGroot 测试模型；
2. 实现多维 HK；
3. 实现范围校验与确定性测试；
4. 实现 M08 注册表；
5. 先输出方差、群间差异、跨群体边比例；
6. 再增加分布形态/双峰性指标；
7. 统一 $P_0$ 与 $P_t$ 的时间语义；
8. 增加指标公式版本记录。

## Sprint 5

1. M09 滑动均值、斜率、方差和 AC1；
2. 使用无转变/有转变模拟数据验证预警特征；
3. 实现 no_op；
4. 实现 Feed 多样性插件；
5. 实现桥接插件；
6. 建立动作计划、校验、调度、执行、测量日志；
7. 验证动作生效轮次和环境变量确实变化。

## Sprint 6

1. 定义完整状态对象与 clone 语义；
2. 实现实验组工厂；
3. 建立固定初始状态的对照与策略组；
4. 实现 seed 与随机流管理；
5. 记录每轮状态、指标、环境、动作和事件；
6. 构造 Transition Builder；
7. 导出 JSONL 与 Parquet；
8. 完成端到端测试与数据一致性检查。
