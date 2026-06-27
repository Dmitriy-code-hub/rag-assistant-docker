import os, re, json
from pathlib import Path
import torch, fitz, pandas as pd
from docx import Document as DocxDocument
from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
from langchain_community.vectorstores import FAISS
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain.docstore.document import Document
from langchain.text_splitter import RecursiveCharacterTextSplitter


# === Оновлення filename_map ===
def update_filename_map():
    course_dir = Path("/app/backend/course_material")
    map_path = Path(__file__).resolve().parent / "filename_map.json"
    supported_ext = (".pdf", ".docx", ".csv", ".xls", ".xlsx", ".xlsm")
    filename_map = {f.name: f.name for f in course_dir.glob("*") if f.suffix.lower() in supported_ext}
    with open(map_path, "w", encoding="utf-8") as f:
        json.dump(filename_map, f, indent=2)
    print("🔄 filename_map.json оновлено.")
update_filename_map()


# === Завантаження документів ===
def extract_documents_from_files(folder):
    docs = []
    for fn in os.listdir(folder):
        fp = os.path.join(folder, fn)
        if fn.endswith(".pdf"):
            pdf = fitz.open(fp)
            for i, p in enumerate(pdf):
                t = p.get_text().strip()
                if t:
                    docs.append(Document(page_content=t, metadata={"source": fn, "page": i}))
        elif fn.endswith(".docx"):
            d = DocxDocument(fp)
            t = "\n".join(p.text for p in d.paragraphs if p.text.strip())
            if t:
                docs.append(Document(page_content=t, metadata={"source": fn}))
        elif fn.endswith(".csv"):
            t = pd.read_csv(fp).to_string(index=False)
            if t:
                docs.append(Document(page_content=t, metadata={"source": fn}))
        elif fn.endswith((".xls", ".xlsx", ".xlsm")):
            try:
                t = pd.read_excel(fp, engine="openpyxl" if fn.endswith("x") else None).to_string(index=False)
                if t:
                    docs.append(Document(page_content=t, metadata={"source": fn}))
            except Exception as e:
                print(f"⚠️ Excel error {fn}: {e}")
    return docs


# === FAISS ===
def create_faiss_index(docs, model_name="sentence-transformers/all-MiniLM-L6-v2"):
    splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)
    chunks = splitter.split_documents(docs)
    emb = HuggingFaceEmbeddings(model_name=model_name)
    db = FAISS.from_documents(chunks, emb)
    db.save_local("backend/vector_index")
    print("✅ FAISS index saved.")


# === Модель Mistral 7B Instruct ===
MODEL_PATH = os.getenv("MISTRAL_MODEL_PATH", "/app/hf_cache/mistral_local")
bnb_cfg = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_use_double_quant=True,
    bnb_4bit_compute_dtype=torch.float16,
    bnb_4bit_quant_type="nf4"
)

model = AutoModelForCausalLM.from_pretrained(
    MODEL_PATH,
    quantization_config=bnb_cfg,
    device_map="auto",
    local_files_only=True,
    low_cpu_mem_usage=True
)
tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH, local_files_only=True, use_fast=True)
tokenizer.pad_token = tokenizer.eos_token
tokenizer.padding_side = "left"


# === Ембеддинги та індекс ===
embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2",
    model_kwargs={"device": "cpu"}
)
db = FAISS.load_local("backend/vector_index", embeddings, allow_dangerous_deserialization=True)


# === Генерація ===
# === Генерація ===
def generate_answer(prompt: str, max_new_tokens=650) -> str:
    """
    Оптимизированная генерация для Mistral 7B Instruct:
    - без повторов и эха
    - с контролем формата и официального стиля
    - полностью детерминированная (для консистентных ответов)
    """
    inputs = tokenizer(prompt, return_tensors="pt").to("cuda")

    with torch.no_grad():
        output = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            temperature=0.35,              # ниже = более формально и точно
            top_p=0.9,
            do_sample=False,               # детерминированно
            repetition_penalty=1.1,
            length_penalty=1.05,
            pad_token_id=tokenizer.eos_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )

    text = tokenizer.decode(output[0], skip_special_tokens=True)
    text = re.sub(r"(?s)\[INST\].*?\[/INST\]", "", text)
    text = re.sub(r"\s+", " ", text).strip()

    # --- удаление дубликатов ---
    sentences = re.split(r'(?<=[.!?])\s+', text)
    result = []
    for s in sentences:
        if not s.strip():
            continue
        if all(_similarity(s, r) < 0.8 for r in result):
            result.append(s)
    text = " ".join(result).strip()

    # --- удаление эхо-промпта и цитат в начале ---
    text = re.sub(r"^Ти\s*—\s*юрист.*?(?=[А-ЯІЇЄҐ])", "", text, flags=re.DOTALL)
    text = re.sub(r"^[-•\s]*Відомості.*?(?=[А-ЯІЇЄҐ])", "", text, flags=re.DOTALL)
    text = re.sub(r"^[-•\s]*Додаток.*?(?=[А-ЯІЇЄҐ])", "", text, flags=re.DOTALL)
    text = text.strip()

    return text


def _similarity(a: str, b: str) -> float:
    """Простая метрика схожести по словам"""
    sa, sb = set(a.lower().split()), set(b.lower().split())
    return len(sa & sb) / max(1, len(sa | sb))


# === Пошук + офіційна відповідь ===
def query_index_with_sources(question: str):
    results = db.similarity_search(question, k=3)
    if not results:
        return (
            "Відсутні достатні правові матеріали для формування обґрунтованої відповіді.",
            []
        )

    fragments, sources = [], []
    for i, d in enumerate(results[:2], 1):
        text = re.sub(r"\s+", " ", d.page_content.strip())
        if len(text) > 1200:
            text = text[:text.rfind(". ", 0, 1200) + 1] + "..."
        src = Path(d.metadata.get("source", "")).name
        page = int(d.metadata.get("page", 0)) + 1
        fragments.append(f"{text} ({src}; стор. {page})")
        sources.append({
            "id": i,
            "document": src,
            "page": page,
            "quote": text
        })

    context = "\n\n".join(fragments)
    if len(context) > 3500:
        context = context[:context.rfind('. ', 0, 3500) + 1]

    # === Промпт експертного рівня ===
    prompt = (
        f"[INST] Ти — державний експерт-юрист Міністерства юстиції України. "
        f"Підготуй офіційне правове роз’яснення українською мовою у стилі міністерського документа, "
        f"з чіткою логічною структурою, юридичними формулюваннями та коректними посиланнями на норми права. "
        f"Почни одразу з суті, без вступних фраз типу «У межах повноважень» або «Офіційне роз’яснення». "
        f"Не додавай розділ «Sources» або «Посилання». Не пиши речення «Недостатньо правової підстави...». "
        f"Використовуй конструкції на кшталт: «Відповідно до», «Положення статті… передбачають», «Таким чином, ...». "
        f"Заверши текст висновком у діловому стилі. "
        f"\n\nКонтекст для аналізу (не вставляй дослівно):\n{context}\n\n"
        f"Питання: {question} [/INST]"
    )

    ans = generate_answer(prompt)

    # === Постобробка ===
    ans = re.sub(r"(?i)(sources?|references?|посилання).*", "", ans)
    ans = re.sub(r"(?i)^(\s*У межах|В межах|In accordance|According).*?(?=[А-ЯІЇЄҐ])", "", ans)
    ans = re.sub(r"\[.*?\]", "", ans)
    ans = re.sub(r"Недостатньо правової підстави.*", "", ans)
    ans = re.sub(r"\s+", " ", ans).strip()
    if not re.search(r"[.!?…]$", ans):
        ans += "."

    if not ans.strip():
        ans = (
            "На підставі наданого контексту сформулювати чітке правове роз’яснення неможливо без уточнення фактичних обставин."
        )

    return ans, sources
