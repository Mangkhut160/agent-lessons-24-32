from .utils import get_llm
from agent.common.configuration import settings

llm = get_llm(api_key=settings.llm.api_key,
              model_name=settings.llm.model_name,
              base_url=settings.llm.base_url)

