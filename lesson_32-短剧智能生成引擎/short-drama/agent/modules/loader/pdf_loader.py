
from typing import List
from langchain_community.document_loaders import UnstructuredFileLoader
import tqdm


class CustomizedPdfLoader(UnstructuredFileLoader):
    def _get_elements(self) -> List:

        def pdf2text(filepath):
            import fitz  # pyMuPDF里面的fitz包，不要与pip install fitz混淆
            doc = fitz.open(filepath)
            resp = ""

            b_unit = tqdm.tqdm(total=doc.page_count, desc="PDFLoader context page index: 0")
            for i, page in enumerate(doc):
                b_unit.set_description("PDFLoader context page index: {}".format(i))
                b_unit.refresh()
                text = page.get_text("")
                resp += text + "\n"

                # 更新进度
                b_unit.update(1)
            return resp

        text = pdf2text(self.file_path)
        from unstructured.partition.text import partition_text
        return partition_text(text=text, **self.unstructured_kwargs)
