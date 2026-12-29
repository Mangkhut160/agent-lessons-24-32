
import os
from functools import lru_cache
from agent.common.configuration_wizard import ConfigWizard, configclass, configfield


@configclass
class LLMConfig(ConfigWizard):
    """Configuration class for the llm connection.
    """

    api_key: str = configfield(
        "api_key",
        default="EMPTY",
        help_txt="API kEY.",
    )
    base_url: str = configfield(
        "base_url",
        default="",
        help_txt="The url of the online llm inference service.",
    )
    model_name: str = configfield(
        "model_name",
        default="",
        help_txt="The name of the hosted model.",
    )


@configclass
class TextSplitterConfig(ConfigWizard):
    """Configuration class for the Text Splitter.

    :cvar chunk_size: Chunk size for text splitter. Tokens per chunk in token-based splitters.
    :cvar chunk_overlap: Text overlap in text splitter.
    """
    splitter_name: str = configfield(
        "splitter_name",
        default="ChineseTextSplitter",
        help_txt="Chunk size for text splitting.",
    )

    chunk_size: int = configfield(
        "chunk_size",
        default=510,
        help_txt="Chunk size for text splitting.",
    )
    chunk_overlap: int = configfield(
        "chunk_overlap",
        default=200,
        help_txt="Overlapping text length for splitting.",
    )


@configclass
class AgentConfig(ConfigWizard):

    llm: LLMConfig = configfield(
        "llm",
        env=False,
        help_txt="The configuration for the server hosting the Large Language Models.",
        default=LLMConfig(),
    )
    text_splitter: TextSplitterConfig = configfield(
        "text_splitter",
        env=False,
        help_txt="The configuration for text splitter.",
        default=TextSplitterConfig(),
    )


@lru_cache
def get_config() -> "ConfigWizard":
    """Parse the application configuration."""
    config = AgentConfig.from_file(os.getcwd() + "/conf/config.yaml")
    if config:
        return config
    raise RuntimeError("Unable to find configuration.")


settings = get_config()
