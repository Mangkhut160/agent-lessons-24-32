# 短剧生产线 AI 生产节点与模型调用说明

## 1 全链路总览

整条生产链路可归纳为 **4 个文本决策节点 + 3 个生成节点**：

```text
小说 / 梗概
  ↓ ① 场次拆分（文本模型）
场次
  ↓ ② 人物归纳（文本模型）
角色库 ── ③ 角色定妆（图像模型）
  ↓ ④ 分镜脚本生成（文本模型）
分镜脚本
  ↓ ⑤ 子分镜拆分（文本模型）
子分镜 ── ⑥ 关键帧 / 首帧生成（图像模型）
  ↓ ⑦ 视频片段生成（视频模型）
视频片段 / 素材库
```

前 5 步负责判断“拍什么、怎么拆”，后 2 步负责把文字和参考条件变成画面与视频。任务队列、引用关系、时间轴校验和素材版本负责把各节点串成可回溯、可重试的生产闭环。

---

## 2 七个核心 AI 节点

| 节点 | 模型任务 | 接口入口 | 指令与调用位置 | 产物 |
| --- | --- | --- | --- | --- |
| ① 小说拆场次 | `scene_split` | `POST /scenes/generate` | 指令见 [prompts.py](../code/apps/api/app/providers/volcengine/prompts.py)，入口见 [scenes.py](../code/apps/api/app/api/scenes.py)，调用见 [text.py](../code/apps/api/app/providers/volcengine/text.py) | 场次标题、地点、时间、人物、冲突、概要和正文 |
| ② 归纳出场人物 | `character_sync` | `POST /scenes/{id}/confirm`、`POST /scenes/{id}/characters/sync` | 指令见 [prompts.py](../code/apps/api/app/providers/volcengine/prompts.py)，入口见 [scenes.py](../code/apps/api/app/api/scenes.py)、[characters.py](../code/apps/api/app/api/characters.py) | 角色标准名、别名、人物描述、出场顺序和场次 |
| ③ 生成角色定妆 | `portrait.generate` | `POST /characters/{id}/portraits` | 入口见 [characters.py](../code/apps/api/app/api/characters.py)，图像任务见 [executors.py](../code/apps/api/app/providers/mock/executors.py)，适配器见 [image.py](../code/apps/api/app/providers/volcengine/image.py) | 同一角色 4 张定妆候选，进入素材版本栈 |
| ④ 场次生成分镜脚本 | `script_generate` | `POST /scripts/generate` | 指令见 [prompts.py](../code/apps/api/app/providers/volcengine/prompts.py)，入口见 [scripts.py](../code/apps/api/app/api/scripts.py) | 视频片段级脚本、风格、光影、音效、负向词和默认人物 |
| ⑤ 脚本拆子分镜 | `subshot_split` | `POST /scripts/{id}/split` | 指令见 [prompts.py](../code/apps/api/app/providers/volcengine/prompts.py)，入口见 [scripts.py](../code/apps/api/app/api/scripts.py)，时间轴规整见 [timeline.py](../code/apps/api/app/domain/timeline.py) | 3~6 个连续子分镜、台词、景别、机位、运镜和生图提示词 |
| ⑥ 生成关键帧 / 首帧 | `keyframe.generate` | `POST /subshots/{id}/keyframes` | 入口见 [references.py](../code/apps/api/app/api/references.py)，图像任务见 [executors.py](../code/apps/api/app/providers/mock/executors.py)，适配器见 [image.py](../code/apps/api/app/providers/volcengine/image.py) | 文生图或参考图生图结果，回挂子分镜首帧或参考帧 |
| ⑦ 生成视频片段 | `video.generate` | `POST /scripts/{id}/video` | 入口见 [generations.py](../code/apps/api/app/api/generations.py)，视频任务见 [executors.py](../code/apps/api/app/providers/mock/executors.py)，适配器见 [video.py](../code/apps/api/app/providers/volcengine/video.py) | 视频素材入库，并回挂到脚本当前视频 |

---

## 3 一次生成如何流转

所有 AI 节点共用同一套任务链：

```text
前端动作
  ↓
API 路由：校验 revision / 幂等键 / 对象状态
  ↓
Job 表：保存输入快照、参数和模型任务类型
  ↓
JobRunner → Executor：按 job_type 路由到文本、图像或视频 Provider
  ↓
Provider：组织产品指令并调用模型，或使用 Mock 返回夹具
  ↓
effects.py：在事务内写回业务表、素材版本和引用
```

统一执行入口位于 [executors.py](../code/apps/api/app/providers/mock/executors.py)，业务落库位于 [effects.py](../code/apps/api/app/jobs/effects.py)。

---

## 4 四类文本模型任务的指令结构

四类文本任务不再共用简单 JSON 提示，而是在 [prompts.py](../code/apps/api/app/providers/volcengine/prompts.py) 中分别定义正式产品指令。

每个任务包含：

1. 角色定位与本节点目标。
2. 必须遵守的业务规则和硬性约束。
3. 输入字段语义和可用上下文。
4. 防提示词注入、忠实原文、禁止编造的要求。
5. 固定输出 JSON 结构。
6. 任务级温度和后端结果校验。

模型收到的业务上下文不只包括原文，还包括：

- `projectContext`：项目名、题材、画幅和视觉风格。
- `existingCharacters`：已有角色、别名和描述，用于人物合并。
- `availableCharacters`：可用角色 ID 白名单，用于脚本和子分镜选择人物。
- `scene` / `script`：当前场次或脚本的完整快照。

---

## 5 后端必须兜住的规则

模型输出不能直接信任，关键约束在 [text.py](../code/apps/api/app/providers/volcengine/text.py) 和 [effects.py](../code/apps/api/app/jobs/effects.py) 中再次校验：

- 场次数量与 `sceneCount` 不一致时任务失败。
- `characterIds` 只能来自项目现有角色，模型编造的 ID 会被丢弃。
- 人物描述自动补齐定妆一致性要求。
- 分镜脚本目标时长限制在 4~30 秒。
- 子分镜数量限制为 3~6 段。
- 子分镜时间轴强制从 0 开始、连续、无重叠，并在目标时长处结束。
- 景别、机位、运镜、镜头类型必须使用产品枚举。
- 参考图、关键帧和视频产物统一进入不可变素材版本与引用体系。

---

## 6 支撑模块

| 模块 | 作用 |
| --- | --- |
| [prompts.py](../code/apps/api/app/providers/volcengine/prompts.py) | 统一维护不同 AI 节点的产品级指令 |
| [text.py](../code/apps/api/app/providers/volcengine/text.py) | 文本模型调用、JSON 提取和后端规整 |
| [model_context.py](../code/apps/api/app/api/model_context.py) | 给模型提供受控项目风格与角色目录 |
| [executors.py](../code/apps/api/app/providers/mock/executors.py) | 将业务任务路由到文本、图像或视频模型 |
| [effects.py](../code/apps/api/app/jobs/effects.py) | 把模型结果写回场次、角色、脚本、子分镜和素材 |
| [timeline.py](../code/apps/api/app/domain/timeline.py) | 保证生成时间轴连续、无断档、无重叠 |
| [references.py](../code/apps/api/app/api/references.py) | 人物、首帧、参考帧和素材库之间的引用链路 |

---

## 7 结论

短剧创作的必要 AI 环节可以简化为：

```text
场次拆分 → 人物归纳 → 角色定妆 → 分镜脚本 → 子分镜 → 关键帧 → 视频
```

其中前 5 个节点是文本模型的判断与结构化决策，后 2 个节点是图像和视频模型的多媒体生成。所有节点共享同一套任务、幂等、引用、版本和素材体系，因此既能按默认流程自动推进，也能在任意节点重抽、替换和回溯。
