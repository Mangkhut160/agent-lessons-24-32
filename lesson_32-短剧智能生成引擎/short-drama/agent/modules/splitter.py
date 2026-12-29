import re
from typing import List
from langchain_text_splitters import CharacterTextSplitter


class ChapterSplitter(CharacterTextSplitter):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def split_text(self, text: str) -> List[str]:

        chapter_pattern = re.compile(r'(第[一二三四五六七八九十百千万\d]+[章节][^\n]*)')
        chapter_list = []

        chapters = chapter_pattern.split(text)

        if len(chapters) < 2:
            return chapters

        for i in range(1, len(chapters), 2):
            if len(chapters[i]) < 10: continue
            chapter_title = chapters[i]
            chapter_content = chapters[i + 1]
            chapter_list.append(f"{chapter_title}\n{chapter_content}")

        return chapter_list


class ParagraphSplitter(CharacterTextSplitter):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def split_text(self, text: str) -> List[str]:

        paragraphs = []
        sub_paras = []
        for para in text.split("\n\n\n"):
            if len(para) < 100:
                sub_paras.append(para)
            else:
                sub_paras.append(para)
                paragraphs.append("\n\n\n".join(sub_paras).strip())
                sub_paras = []

        return paragraphs


if __name__ == "__main__":
    import nltk, os
    nltk.data.path = [os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "nltk_data")] \
                     + nltk.data.path

    from langchain_community.document_loaders import TextLoader
    file_path = "/Users/ethan/Desktop/流浪地球.txt"
    loader = TextLoader(file_path=file_path)
    docs = loader.load()

    splitter = ChapterSplitter()
    chunks = splitter.split_documents(docs)
    for i, chunk in enumerate(chunks):
        print("===============================")
        print(i, len(chunk.page_content), [chunk])
