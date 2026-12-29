from functools import lru_cache

from agent.common.utils import logger
from agent.connector.openai_compatible_llm import OpenAILLM


@lru_cache
def get_llm(api_key, model_name, base_url):
    try:
        model = OpenAILLM(model_name=model_name,
                          api_key=api_key,
                          base_url=base_url)

        return model
    except Exception as e:
        logger.error(e)
        raise RuntimeError(f"Please check your llm cfg and make sure the api service is available !")





