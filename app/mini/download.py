from pathlib import Path
from huggingface_hub import snapshot_download

snapshot_download('HuggingFaceTB/SmolLM2-135M-Instruct',
    revision='12fd25f77366fa6b3b4b768ec3050bf629380bac',
    local_dir=Path(__file__).parent/'base',
    allow_patterns=['model.safetensors','config.json','tokenizer.json','tokenizer_config.json','special_tokens_map.json','generation_config.json'])

