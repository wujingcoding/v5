# 18　V5.4　让模型修正错误，并知道何时停止

当第一条 SQL 不可用时，后端可以把具体问题反馈给模型，再尝试一次。这种做法常称为 SQL 纠错。关键有两点，错误信息只包含修正所必需的内容，重新生成也必须重新检查。

## 跟一次失败后的恢复

在 [test_warehouse.py](../tests/test_warehouse.py) 中找到 `test_new_sql_and_correction`。测试里的 `ask` 函数模拟模型网关，故意让它第一次用一个不存在的字段，第二次换成目录里的字段。

| 次序 | 发生了什么 | 如何观察 |
|---|---|---|
| 1 | 首个候选包含 `SUM(unknown)` | 在 `generate` 返回处查看 candidate |
| 2 | 字段检查发现目录中没有 unknown | 在 `check_fields` 的异常处停住 |
| 3 | 生成可公开的纠错提示 | 在 `Warehouse.analyze` 查看 feedback |
| 4 | 模型第二次提交 `MAX(has_service)` 并按城市分组 | 查看第二次调用中的 `data["correction"]` |
| 5 | 重新做 AST、查询计划检查并读取结果 | 检查 `attempts == 2`，结果中有 8 座城市 |

```mermaid
flowchart TD
    Start[核对权限与快照] --> Candidate[生成候选]
    Candidate --> Validate[检查 AST 和字段]
    Validate --> Cost[检查查询计划]
    Cost --> Run[受限执行]
    Run --> Result[输出数据表]
    Validate -- 拒绝 --> Feedback[整理可公开提示]
    Cost -- 超出预算 --> Feedback
    Run -- 数据库报错 --> Feedback
    Feedback --> Retry{可重试且仍有额度}
    Retry -- 是 --> Candidate
    Retry -- 否 --> Stop[给出无法完成的解释]
```

[store.py](../backend/warehouse/store.py) 的 `analyze` 里设有明确上限。在线模式最多提交三次候选，即首次生成加两次纠错。离线模式只运行一次固定的解析逻辑，相同输入重复运行通常不会带来改进。空候选或没有以 SELECT 开头的候选会提前停止。网关超时、模型结构解析失败等由外层调用逻辑处理，不属于这里的 SQL 修复循环。

`feedback` 包含受控提示和上次候选，数据库异常会被替换为简短提示。不要把底层堆栈、连接字符串或用户查询到的原始数据拼进纠错请求。重试时国家、品牌和日期的授权参数继续使用首次检查的结果。

## 做一次三步验证

在 V5 根目录执行以下命令，测试都能在没有模型密钥的情况下运行。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_warehouse.py -k new_sql_and_correction -q
.\.venv\Scripts\python.exe -m pytest tests/test_warehouse.py -k bounded_retries -q
.\.venv\Scripts\python.exe -m pytest tests/test_warehouse.py -k composable_demo -q
```

第一条验证可以修复的候选。第二条连续提交缺少 GROUP BY 的查询，三次后应停止，返回 `unsupported` 和空结果。第三条验证计算口径，包含更改阈值后城市集合是否正确，以及连续三个月每个月的城市占比之和是否接近 100%。由于每行保留两位小数，测试为累计误差保留了少量空间。

## 哪些错误无法靠自动纠正发现

以售后占比为例。若在计算前筛掉没有售后能力的网点，查询依旧能执行，但答案可能变成 100%。数据库没有报错，重试机制也就没有介入的信号。

上线前建议给每条重要问题准备三类基准。

1. **范围基准**记录测试账号、授权市场、品牌、快照和历史条件。
2. **结果基准**保存人工核对过的列、行、金额或比例，对排序与舍入规则作明确说明。优先比较结果，再比较 SQL 文本。同一个问题可能有多种正确写法。
3. **拒绝基准**覆盖未授权国家、缺失月份和数据源中没有的指标。系统应当区分“能查询但结果为空”“数据不足”和“无权限”。

模型替身测试说明流程能处理成功、失败和修复，无法直接反映真实模型的准确率。配置自己的网关时，应分别记录首次成功率、修复后成功率、正确拒绝率、响应耗时以及每次请求消耗的模型调用次数。只有在相同账号、时间、知识库和测试集下，版本间的结果才有可比性。
