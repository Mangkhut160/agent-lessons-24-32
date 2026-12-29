# 报名清洗结果审计（signup-audit）

- 审计对象：`output/registration-status.csv`、`reports/audit-summary.md`
- 依据：`input/registrations.csv`、`input/event_rules.md`
- 审计方式：按规则独立重算后与两个输出文件逐项比对（`input/`、`output/` 未做任何修改）

## 结论：**PASS**

## 检查项与结果

| # | 检查项 | 结果 |
| ---: | --- | --- |
| 1 | 输入行数 / 输出行数 | 20 / 20，一致 |
| 2 | 输出列结构 | `registration_id,name,phone,email,status,reason`，符合要求 |
| 3 | `status` 取值合法性 | 仅出现 `confirmed`、`waitlist`、`excluded`、`needs_fix`、`duplicate`，无越界值 |
| 4 | 五状态人数（重算 vs CSV vs 摘要） | 均为 confirmed 10 / waitlist 4 / excluded 3 / needs_fix 2 / duplicate 1，合计 20 |
| 5 | 逐行状态比对 | 20 行 `registration_id` 与 `status` 与重算结果完全一致，0 处不符 |
| 6 | 确认名单顺序与容量 | 重算确认名单 10 人，顺序与摘要一致；容量上限 10 未被突破 |
| 7 | 候补名单构成 | R005、R014（pending）与 R019、R020（超容量）共 4 人，与摘要一致 |
| 8 | 异常明细 | R003 duplicate、R004 needs_fix（手机号）、R016 needs_fix（邮箱）、R008/R010/R018 excluded，与摘要一致 |
| 9 | 原始字段保留 | 输出中姓名、手机号、邮箱与输入逐字一致（规范化仅用于比较） |

## 重算的关键数据

**各状态人数**

| 状态 | 人数 |
| --- | ---: |
| `confirmed` | 10 |
| `waitlist` | 4 |
| `excluded` | 3 |
| `needs_fix` | 2 |
| `duplicate` | 1 |
| **合计** | **20** |

**确认名单（按报名时间升序，同时间按 ID 升序）**

| 顺位 | registration_id |
| ---: | --- |
| 1 | R001 |
| 2 | R002 |
| 3 | R006 |
| 4 | R007 |
| 5 | R009 |
| 6 | R011 |
| 7 | R012 |
| 8 | R013 |
| 9 | R015 |
| 10 | R017 |

**重算要点**

- 手机号规范化（去空格、连字符）后校验 `1[3-9]` 开头的 11 位号码；R004 为 8 位，判 `needs_fix`。
- 邮箱格式校验：R016 `xu[at]example.com` 无效，判 `needs_fix`。
- 重复手机号：R002 与 R003 规范化后同为 `13800001002`，保留较早的 R002，R003 判 `duplicate`。
- 有效付费报名按时间排序：第 1–10 位进入确认名单，第 11 位 R019、第 12 位 R020 进候补；`pending` 的 R005、R014 直接进候补且不占名额。
- `unpaid`/`refunded`：R008、R018（unpaid）、R010（refunded）判 `excluded`。

## 不符项

无。
