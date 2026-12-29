"""知识资产包。"""

from chatbi.knowledge.catalog import TABLE_CATALOG, FOREIGN_KEYS
from chatbi.knowledge.metrics import METRICS
from chatbi.knowledge.dimensions import DEFAULT_VALUE_ENTRIES
from chatbi.knowledge.fewshot import FEW_SHOT_EXAMPLES

__all__ = [
    "TABLE_CATALOG",
    "FOREIGN_KEYS",
    "METRICS",
    "DEFAULT_VALUE_ENTRIES",
    "FEW_SHOT_EXAMPLES",
]
