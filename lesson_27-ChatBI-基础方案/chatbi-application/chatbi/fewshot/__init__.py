"""动态 Few-shot 示例模块

基于 Milvus 向量数据库 + 语义相似度检索，
根据用户输入动态检索最相似的 query-SQL 示例注入 Prompt。
同时提供高维列专有名词检索工具，帮助 Agent 准确匹配品牌名、地名等。
"""

from chatbi.fewshot.selector import FewShotSelector, build_few_shot_selector, format_few_shot_examples
from chatbi.fewshot.proper_nouns import build_proper_noun_index, create_proper_noun_tool

__all__ = [
    "FewShotSelector",
    "build_few_shot_selector",
    "format_few_shot_examples",
    "build_proper_noun_index",
    "create_proper_noun_tool",
]
