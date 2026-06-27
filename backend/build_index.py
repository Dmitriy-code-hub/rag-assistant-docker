import os
from pathlib import Path
from langchain_community.vectorstores import FAISS
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.document_loaders import (
    TextLoader, PyPDFLoader, UnstructuredWordDocumentLoader, CSVLoader
)

embedding_model = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)

def load_documents_from_directory(directory: str):
    docs = []
    for root, _, files in os.walk(directory):
        for file in files:
            path = Path(root) / file
            suffix = path.suffix.lower()

            try:
                if suffix == ".txt":
                    loader = TextLoader(str(path), autodetect_encoding=True)
                elif suffix == ".pdf":
                    loader = PyPDFLoader(str(path))
                elif suffix == ".docx":
                    loader = UnstructuredWordDocumentLoader(str(path))
                elif suffix == ".csv":
                    loader = CSVLoader(str(path))
                else:
                    continue  # Unsupported file

                docs.extend(loader.load())
            except Exception as e:
                print(f"❌ Ошибка загрузки {path}: {e}")

    return docs

# ✅ Загружаем документы
documents = load_documents_from_directory("/app/backend/course_material")

if not documents:
    raise ValueError("❌ Нет загруженных документов. Убедись, что в папке 'materials' есть читаемые файлы.")

# ✅ Строим FAISS-индекс
vectorstore = FAISS.from_documents(documents, embedding_model)

# ✅ Сохраняем локально
vectorstore.save_local("backend/vector_index")
print("✅ FAISS-индекс успешно создан и сохранён в 'vector_index/'")
