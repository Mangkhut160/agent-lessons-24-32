from .pdf_loader import CustomizedPdfLoader
from .doc_loader import CustomizedDocLoader

LOADER_MAPPING = {
    "TextLoader": [".txt"],
    "CustomizedPdfLoader": [".pdf"],
    "CustomizedDocLoader": [".docx", ".doc"]
}

