import os
from backend.llm_utils import (
    extract_documents_from_files,
    create_faiss_index,
    query_index_with_sources
)

if __name__ == "__main__":
    folder = "backend/course_material"
    if not os.path.exists("backend/vector_index"):
        docs = extract_documents_from_files(folder)
        print(f"📄 Загружено {len(docs)} документов.")
        create_faiss_index(docs)
    else:
        print("📦 Используется сохранённый FAISS-индекс.")

    while True:
        question = input("\n❓ Введите вопрос (или 'exit'): ")
        if question.lower() == "exit":
            break
        answer, sources = query_index_with_sources(question)
        print("\nОтвет:")
        print(answer)
        print("\nИсточники:")
        for src in sources:
            print(f"📄 {src['document']}, стр. {src['page']}: {src['quote']}")
