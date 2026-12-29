from openai import OpenAI
from langchain_core.outputs import GenerationChunk


class OpenAILLM:

    def __init__(self, model_name, api_key, base_url):

        self.model_name = model_name
        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url
        )

    def stream(self,
              system: str,
              prompt: str):
        response = self.client.chat.completions.create(
            model=self.model_name,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt}
            ],
            stream=True
        )
        for res in response:
            token = res.choices[0].delta.content
            if token: yield GenerationChunk(text=token)

    def call(self,
              system: str,
              prompt: str):
        # print(system)
        # print(prompt)
        response = self.client.chat.completions.create(
            model=self.model_name,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt}
            ],
            stream=False
        )
        return response.choices[0].message.content


if __name__ == '__main__':
    from agent.common.configuration import settings
    llm = OpenAILLM(settings.llm.model_name, settings.llm.api_key, settings.llm.base_url)
    llm.call(system="", prompt="hello")
