"""Build the embed model GGUF from the official intfloat/multilingual-e5-small with the pinned llama.cpp.

Why not the converter as shipped: this model's architecture is "BertModel" but its tokenizer is XLM-RoBERTa
(SentencePiece unigram). llama.cpp's BertModel path always writes a WordPiece ("bert") tokenizer, so most
words become the unknown token and unrelated texts get near-identical vectors. This routes the vocabulary
through the converter's own XLM-RoBERTa path and leaves the BERT weights and position embeddings alone.

    D=.local/e5-src; REV=614241f622f53c4eeff9890bdc4f31cfecc418b3
    for f in config.json tokenizer.json tokenizer_config.json special_tokens_map.json \
             sentencepiece.bpe.model model.safetensors modules.json 1_Pooling/config.json; do
      mkdir -p "$D/$(dirname $f)"
      curl -sSfL -o "$D/$f" "https://huggingface.co/intfloat/multilingual-e5-small/resolve/$REV/$f"
    done
    uv venv .local/convert-venv --python 3.12
    uv pip install --python .local/convert-venv/bin/python torch==2.11.0 --index-url https://download.pytorch.org/whl/cpu
    uv pip install --python .local/convert-venv/bin/python 'numpy~=2.2.6' sentencepiece==0.2.0 transformers==4.57.6 \
        'protobuf<5' pyyaml safetensors requests
    .local/convert-venv/bin/python -I scripts/convert_embed.py $D --outtype q8_0 \
        --outfile models/embedding/multilingual-e5-small-spm-Q8_0.gguf

torch is needed only here, never by the app. Check the result with `uv run pytest -m llm`, which compares
the server's tokens and vectors with tests/golden/embed_reference.json. To regenerate that file from the
official model:

    .local/convert-venv/bin/python -I scripts/convert_embed.py --reference $D
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

LLAMA = Path(__file__).resolve().parent.parent / ".local" / "llama.cpp"
sys.path[:0] = [str(LLAMA / "gguf-py"), str(LLAMA)]  # explicit: `python -I` adds no script directory

REFERENCE = Path(__file__).resolve().parent.parent / "tests" / "golden" / "embed_reference.json"
REFERENCE_TEXTS = [
    "passage: share price increase",
    "passage: share price decline",
    "passage: barrels of solvent",
    "passage: pounds of solvent",
    "passage: premium customers",
    "passage: total ransom demands",
    "passage: banana bread recipe",
    "passage: Orvane reinstates chief designer Mara Quint",
    "passage: Quint returns to Orvane",
    "passage: Storm floods Alder Falls farms",
    "passage: Rep. Dana Whitfield announced she would resign from the House on Dec. 1.",
    "passage: Ohio Congresswoman Dana Whitfield will resign following a House Ethics report.",
    "passage: Dana Whitfield is serving her fifth term in the House.",
    "passage: Orvane agreed to buy Kestrel Labs in a $43.9 billion all-stock deal announced Monday.",
    "passage: The fire could send a plume of smoke up to 100 miles (160km) downwind.",
    "passage: Harbor Notes’ “privacy mode” blocks screenshots … on Android and iOS — by default.",
    "passage: Attackers installed malware on routers running firmware 4.8.3 via 198.51.100.7.",
    "passage: El gobierno anunció nuevas medidas económicas este lunes.",
    "passage: Le tribunal a rejeté la demande mardi soir.",
    "passage: Die Bundesregierung plant höhere Steuern ab 2027.",
    "passage: Правительство объявило о новых мерах в понедельник.",
    "passage: 政府周一宣布了新的经济措施。",
    "passage: أعلنت الحكومة عن إجراءات اقتصادية جديدة.",
    "query: how do I fix a flat tire",
]


def write_reference(model_dir: str) -> None:
    """Token ids and unit vectors from the reference implementation (transformers, mean pooling)."""
    import torch
    from transformers import AutoModel, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    model = AutoModel.from_pretrained(model_dir, local_files_only=True, use_safetensors=True).eval()
    items = []
    for text in REFERENCE_TEXTS:
        enc = tok(text, return_tensors="pt")
        with torch.no_grad():
            vec = model(**enc).last_hidden_state[0].mean(dim=0)  # one text, no padding: a plain mean
        vec = vec / vec.norm()
        items.append({"text": text, "tokens": enc["input_ids"][0].tolist(),
                      "vec": [round(float(x), 5) for x in vec]})
    about = ("intfloat/multilingual-e5-small @ 614241f622f53c4eeff9890bdc4f31cfecc418b3 in transformers: "
             "token ids and L2-normalized mean-pooled vectors. Written by scripts/convert_embed.py --reference.")
    body = ",\n".join("  " + json.dumps(i, ensure_ascii=False, separators=(",", ":")) for i in items)
    REFERENCE.write_text(f'{{"about": {json.dumps(about)},\n "items": [\n{body}\n ]}}\n')
    print(f"wrote {len(items)} reference vectors to {REFERENCE}")


def convert() -> None:
    import convert_hf_to_gguf
    from conversion.bert import BertModel

    wordpiece_vocab = BertModel.set_vocab

    def set_vocab(self) -> None:
        tokenizer = json.loads((self.dir_model / "tokenizer.json").read_text())
        if tokenizer["model"]["type"] == "Unigram":
            self._xlmroberta_set_vocab()
        else:
            wordpiece_vocab(self)

    BertModel.set_vocab = set_vocab
    convert_hf_to_gguf.main()


if sys.argv[1:2] == ["--reference"]:
    write_reference(sys.argv[2])
else:
    convert()
