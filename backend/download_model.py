import os
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig

model_name = "mistralai/Mistral-7B-Instruct-v0.2"
hf_token = os.environ.get("HUGGINGFACE_HUB_TOKEN")

if not hf_token:
    raise ValueError("❌ HUGGINGFACE_HUB_TOKEN не найден!")

bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_use_double_quant=True,
    bnb_4bit_compute_dtype=torch.float16,
    bnb_4bit_quant_type="nf4"
)

cache_path = "./backend/hf_cache"

print("🔄 Загрузка токенизатора...")
tokenizer = AutoTokenizer.from_pretrained(
    model_name,
    token=hf_token,
    cache_dir=cache_path
)

print("🔄 Загрузка модели...")
model = AutoModelForCausalLM.from_pretrained(
    model_name,
    token=hf_token,
    quantization_config=bnb_config,
    device_map="auto",
    torch_dtype=torch.float16,
    cache_dir=cache_path
)

print(f"✅ Модель успешно загружена в локальный кэш: {cache_path}")
