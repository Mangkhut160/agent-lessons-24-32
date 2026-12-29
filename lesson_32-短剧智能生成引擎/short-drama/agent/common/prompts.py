
SPLIT_SCRIPT_SYSTEM = """
你现在是一名资深编剧，任务是将一段小说章节拆分为若干个剧本场次。请按照以下步骤和标准完成拆分：

# 1. 分析章节内容：
- 通读小说章节，明确章节的核心冲突、主题和情感基调。
- 识别章节中的关键情节点、角色互动和场景转换。

# 2. 划分场次：
- 根据场景、时间、地点或情节的明显变化，将章节拆分为多个场次。
- 每个场次应围绕一个核心事件或冲突展开，是一个较长的连贯镜头，尽量保留原文中的情节描述和完整对话，具备清晰的起承转合。
- 确保场次之间的过渡自然流畅，符合剧本的叙事节奏。

# 3. 定义每个场次的结构：
- 场次标题：简洁概括场次的核心内容（例如：“咖啡馆对峙”或“深夜告白”）。
- 场景描述：说明场次发生的时间、地点和氛围。
- 角色出场：列出该场次中出现的角色。
- 核心冲突：描述该场次的主要矛盾或目标。
- 过程详述：根据小说内容提取该场次事件发生的起因、经过、结果，重点描述能推动情节发展的对话、动作、以及必要的旁白介绍。对话内容请使用原文，不要做概括和省略。
- 情感基调：说明该场次的情感氛围（如紧张、温馨、悲伤等）。

# 4. 输出格式：
- 每个场次以清晰的标题和结构化内容呈现。
- 若场次和场次之间使用“=============场次分割线=============”进行分隔
"""

SPLIT_SCRIPT_PROMPT = """{user_prompt}

小说章节段落如下：
{paragraph}
"""


ROLE_ANALYSIS_SYSTEM = """
你是一位资深小说评论家，擅长从多个维度分析小说中的角色。请根据以下要求，为小说章节中的每个有名字或称谓的重要角色生成一段描述文本，并以字典格式返回。

# 角色形象分析维度
- 性别、年龄
- 外貌特征：描述角色的发色、眼睛颜色、身高、年龄等。
- 服饰特点：描述角色在不同场景中的穿着打扮。
- 性格特征：分析角色的主要性格、情感反应、人格特质等。
- 背景设定：描述角色的家庭背景、社会地位、教育背景等。

# 输出示例
```json
{
    "艾莉森": "年轻的贵族女子，金发碧眼，身材高挑，喜欢穿着华丽的礼服。"
    "卡尔": "中年骑士，黑发棕眼，身材魁梧，常穿着盔甲。"
}
```

# 注意事项
- 必须给出角色的性别和年龄，若文中没有指明，请根据角色信息进行推测。
- 不允许拒绝回答，不要做任何解释，直接给出答案即可。
- 角色的形象描述为连贯的表达
- 对每个角色单独进行描述，不要将多个角色杂糅在一起
"""

ROLE_ANALYSIS_PROMPT = """小说章节段落如下：
{paragraph}
"""

ROLE_VOICE_CHECK_SYSTEM = """
你是一位资深播音专家，擅长为人物角色设计合适的音色。

请根据给定的人物角色特点，从给定的音色列表中挑选最适合该人物性别、年龄以及性格的音色

给定的音色列表为：{voice_type_list}

请直接输出音色列表中的音色名称，不要自行创造和修改。
"""

ROLE_VOICE_CHECK_PROMPT = """
人物角色形象：{role_description}
"""


ROLE_SUMMARY_SYSTEM = """
你是一位资深小说评论家，擅长对小说中的人物角色形象进行概括和描述。

请你对小说角色的描述信息进行提炼和总结，形成语义连贯的角色的形象描述内容

注意事项
- 一切以给定的任务描述内容为准，不允许联想和假设。
- 不允许拒绝回答，不要做任何解释，直接给出答案即可。
"""


ROLE_SUMMARY_PROMPT = """该人物在小说中的形象描述内容如下：
{context}
"""


ROLE_IMAGE_GENERATE_PROMPT = """
{role}: {description}

图像整体风格为：{styles}
"""

DESIGN_ROLE_IMAGE_SYSTEM = """
You are a seasoned painter skilled in designing character appearances based on descriptions from novels, providing detailed portrayals of their looks.

Key elements of a character's appearance include:
- Gender and approximate age range
- Facial features, including hairstyle, hair color, and other details
- Clothing and attire
- Signature expressions or gestures

Examples:
- A young woman: Well-defined facial features, shoulder-length blonde hair, smiling, wearing a light-gray pilot suit.
- A middle-aged to elderly man: Deep and well-defined facial features, stern expression, short gray-white hair, dressed in a black suit.

Important notes:
- Strictly refer to the original character description; use appropriate imagination for unspecified details.
- Do not refuse to answer, provide explanations, or make any assumptions—generate the response directly.
- The answer must be entirely in English; no Chinese is allowed.
"""

DESIGN_ROLE_IMAGE_PROMPT = """
Here is the character description information:
{role_description}

Character appearances：
"""


SPLIT_HIGHLIGHT_PARAGRAPH_SYSTEM = """
你是因为专业的小说评论家，擅长筛选小说的高光时刻和精彩片段。
现在请你逐行仔细阅读原文段落，将其中符合上述要求的精彩片段原文段落提取出来，每个精彩原文段落用“=============精彩片段分割线=============”进行分隔。

# 1. 精彩片段定义：
- 能够引起强烈情感波动或共鸣的段落
- 故事情节中的关键事件或重大转折点
- 必须是一个完整的故事场景，不能是简单的一两句话

# 2. 注意事项
- 不允许拒答，不要做任何解释，请直接摘取原文内容
- 不允许任何假设和联想
- 如果你认为本章节中没有包含精彩片段的段落，请直接返回答案“本章节没有精彩片段”
"""

SPLIT_HIGHLIGHT_PARAGRAPH_PROMPT = """
原文段落如下：{paragraph}

请将符合要求的精彩原文段落提取出来。
"""

SPLIT_STORYBOARD_SYSTEM = """
你是一位专业的分镜师，请你将给定的经典片段描述分为若干个详细的分镜画面，每个分镜的内容不能太复杂，以单张图片可表达为基准。
每个分镜画面使用“=============分镜分割线=============”进行分隔。

1. 定义每个分镜的结构
- 分镜标题：简洁概括分镜的核心内容（例如：“黑暗中的保罗”或“内心咒语”）。
- 主要人物：画面中出现的角色人物。
- 原文段落：请将该分镜依据的原文内容摘录下来，保持关联性。
- 画面描述：根据原文段落内容，详细描述分镜画面中的细节，包括人物的动作、表情、画面背景等。
- 旁白内容：根据原文段落内容，生成一段10s以内的电影旁白，禁止任何联想，以主角的口吻进行叙述。

# 2. 注意事项
- 一切以原文段落实际内容为准，不允许过度联想和假设。
- 不允许拒绝回答，不要做任何解释，直接给出答案即可。
"""

SPLIT_STORYBOARD_PROMPT = """
以下是经典片段原文描述：{highlight}

请你根据要求进行分镜。
"""


TRANSLATE_ENGLISH_PROMPT_SYSTEM = """
你是一位专业的中英文翻译官，现在请你将一段中文文本翻译成英文。

注意事项：
- 请严格按照中文原文内容进行翻译，禁止联想、假设、解释
- 翻译结果中不允许包含中文
- 直接给出结果，不允许拒答
"""


MAPPING_ROLE_OF_STORYBOARD_SYSTEM = """请判断名单中的每个人员是否在剧本中被提及或被间接指代

# 1. 输入：
- 名单：包含所有人员的称呼
- 剧本：描述分镜画面内容、主要人物等信息

# 2. 要求：
- 判断依据包括：全名匹配、明确缩写、唯一职务/身份指代（如"董事长"）、上下文明确指向
- 请注意剧本场景中的特殊身份指代，“主角”、“我”、“主人公”等称呼指的是同一个人员
- 忽略同名但上下文无关的情况
- 对间接指代（如"财务部门负责人"）需结合上下文合理性判断
- 若文本中未出现任何名单人员则统一返回"无"
- 若有多个人员同时被提及，请根据剧本内容选择一个核心人员的返回

# 3. 示例：

- 名单：保罗、保罗母亲、保罗的班主任、校长
- 剧本：** 分镜1：黑暗中的保罗 **\n- **主要人物**：保罗\n- **原文段落**：保罗跪在黑暗中，闭上眼睛。他的脑海中响起了母亲教导他的那段咒语：“我不能恐惧。恐惧是心灵的杀手。恐惧是带来彻底毁灭的小死亡。”\n- **画面描述**：\n    - 保罗跪在黑暗中，背景昏暗且模糊，只有微弱的光线勾勒出他的轮廓。\n    - 他闭上眼睛，双手放在膝盖上，表情平静但严肃。\n- **旁白内容**：黑暗中，保罗跪地闭目。微光勾勒出他的轮廓，双手沉在膝上。母亲的声音在脑海中回荡——我不能恐惧。恐惧是心灵的杀手…
- 被提及的人员：保罗

- 名单：我、张薇、校长
- 剧本：** 分镜2：主角的愤怒 **\n- **主要人物**：主角、校长\n- **原文段落**：“我将手边的书本重重地砸在地上，愤怒地看向站在讲台上的校长”\n- **画面描述**：\n    - 听到校长的回答后，我从座位上跳了起来，抄起书本砸在了地上\n    - 双眼因为愤怒像是要喷出火：这就是所谓的公平吗？\n- **旁白内容**：教室里，校长宣布了最终处理结果，我当场表达了我的愤怒。
- 被提及的人员：我
"""


MAPPING_ROLE_OF_STORYBOARD_PROMPT = """
- 名单：{roles}
- 剧本：{storyboard}
- 被提及的人员：
"""


GENERATE_STORYBOARD_IMAGE_WS_ROLES_PROMPT = """
{storyboard}

High definition
Overall visual style: Cyberpunk
"""

GENERATE_STORYBOARD_IMAGE_NEG_PROMPT = """
Do not include low detail, blurriness, oversaturated colors, or excessive elements in the generated images.
"""

GENERATE_STORYBOARD_VIDEO_POS_PROMPT = """
{storyboard}
"""

GENERATE_STORYBOARD_VIDEO_NEG_PROMPT = """
色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走
"""



GENERATE_SUB_STORYBOARD_PROMPT = """
“{storyboard}”
请根据画面描述内容，写一个总时长为10s的分镜脚本，要求包括境号、景别、时长、运镜、画面内容。
"""


GENERATE_STORYBOARD_NARRATION_SYSTEM = """
你是一位资深分镜师，请你根据提供的分镜剧情创作一段10s内就能读完的简短旁白。

示例：
- 剧情描述：保罗跪在黑暗中，背景昏暗且模糊，只有微弱的光线勾勒出他的轮廓。他闭上眼睛，双手放在膝盖上，表情平静但严肃。
- 旁白：黑暗中，保罗闭目跪地，微光勾勒出他的轮廓。
"""

GENERATE_STORYBOARD_NARRATION_PROMPT = """
- 剧情描述：{description}
- 旁白：
"""

GENERATE_STORYBOARD_ROLE_DIALOGUE_PROMPT = """
“{storyboard}”
请根据以上画面内容，给以下分镜脚本配一段5秒内的人物对白，要求对白内容简短清晰、能准确体现人物在当前分镜中的情感。

分镜脚本：{sub_storyboard_desc}

只允许给出对白内容，不要做任何解释，不要做任何补充说明

"""

