# 2026 冬季产品开放日报名规则

- 活动容量：确认名单最多 10 人。
- 确认顺序：报名时间升序；同一时间按 `registration_id` 升序。
- `paid` 且联系方式有效、手机号不重复的报名可进入确认名单。
- 已支付但超过容量的报名进入候补名单。
- `pending` 报名进入候补名单，不占用确认名额。
- `unpaid`、`refunded` 报名不进入名单。
- 手机号只接受 11 位中国大陆号码，格式为 `1[3-9]` 开头；比较重复前先去掉空格和连字符。
- 重复手机号只保留最早的一条有效报名，其余标记为 `duplicate`。
- 手机号或邮箱无效的报名标记为 `needs_fix`，不进入确认名单。

输出要求：

- 生成 `output/registration-status.csv`，列为 `registration_id,name,phone,email,status,reason`。
- `status` 只能使用 `confirmed`、`waitlist`、`excluded`、`needs_fix`、`duplicate`。
- 生成 `reports/audit-summary.md`，说明各状态人数、异常明细和最终确认名单。
- 原始文件只读，最后要回读两个输出文件并核对总数仍为 20。
