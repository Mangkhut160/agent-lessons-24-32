# 架构说明

## 1. 分层

```text
api / web
  -> orchestration
    -> agents
      -> services / domain / rules
        -> config / resources
```

| 层 | 职责 | 目录 |
| --- | --- | --- |
| API | HTTP、鉴权、请求 ID、响应契约 | `src/clinical_agent/api/` |
| Orchestration | State、节点注册、条件边、终止条件 | `src/clinical_agent/orchestration/` |
| Agents | 单节点输入输出与失败处理 | `src/clinical_agent/agents/` |
| Rules | 接诊缺失项与追问规则 | `src/clinical_agent/rules/` |
| Services | ICD-10、DDI、PHI、GraphRAG、FHIR | `src/clinical_agent/services/` |
| Domain | Pydantic 数据模型 | `src/clinical_agent/domain/` |
| Resources | 合成病例和图种子 | `src/clinical_agent/resources/` |
| Config | Settings 与模型客户端 | `src/clinical_agent/config/` |
| Web | Streamlit 演示界面 | `src/clinical_agent/web/` |

## 2. 主链路

```text
intake --信息完整--> diagnosis --诊断可用--> treatment -> coding -> audit
  |                         |
  +--信息不足--> end         +--需要追问--> end
```

多轮接诊：

1. 首轮 `intake` 返回 `intake_warnings`、`follow_up_questions` 和 `awaiting_user_input=True`；
2. 本轮结束，API 返回 `status=awaiting_user_input`；
3. 用户回答后使用同一 `thread_id` 再次请求；
4. Checkpointer 恢复 State，`consultation_history` 追加新消息；
5. 接诊合并历史文本并重新判断完整性；
6. 信息完整后才进入诊断；
7. 诊断需要补充信息时同样结束本轮，下一次回答重新进入接诊。

warning 使用稳定 code 和可读 message：

```text
AGE_MISSING
GENDER_MISSING
VITALS_MISSING
LAB_RESULTS_MISSING
SYMPTOM_DURATION_MISSING
SYMPTOMS_MISSING
MEDICATIONS_NOT_EXTRACTED
ALLERGY_NOT_EXTRACTED
```

策略表位于 `rules/intake.py`。未注册 warning 使用通用追问兜底。达到追问上限且仍不完整时，停止追问（`required_follow_up=False`），条件边放行到诊断，同时设置 `human_review_required=True`，提醒调用方转人工复核。

## 3. 状态设计

`ClinicalState` 保存：

- 输入；
- 各节点结构化输出；
- 路由字段；
- 追问轮次；
- 错误轨迹。

状态字段是节点之间的合同。新增节点时，先明确它读写哪些字段，再改图。

## 4. 依赖方向

- Agent 可以依赖 Service 和 Domain；
- Service 不依赖 Agent；
- Orchestration 只依赖 Agent 和 State；
- API 不直接写业务规则；
- Resources 不反向依赖业务层。

GraphRAG 是可选增强，不是诊断主链路的硬依赖。`GRAPHRAG_ENABLED=false` 时，诊断节点只使用结构化患者信息和模型推理，候选疾病列表为空。

## 5. 设计取舍

- 使用 LangGraph 显式表达条件路由；
- 使用 Pydantic 限制结构；
- 生成节点必须调用真实 OpenAI 兼容模型；
- 使用规则服务处理确定性检查；
- 不把 Streamlit 当作生产前端。
