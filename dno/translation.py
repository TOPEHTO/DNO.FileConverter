import json
import os
import re
from pathlib import Path


def models():
    root = Path(
        os.getenv("DNO_MODELS", "~/.local/share/argos-translate/packages")
    ).expanduser()
    pairs = {}
    for f in root.glob("*/metadata.json"):
        try:
            info = json.loads(f.read_text("utf8"))
            if (f.parent / "model/model.bin").is_file() and (
                f.parent / "sentencepiece.model"
            ).is_file():
                pairs[info["from_code"] + " → " + info["to_code"]] = f.parent
        except (ValueError, OSError, KeyError, TypeError):
            continue
    return pairs


def translate(p, out, pair="", bilingual=False, **opts):
    import ctranslate2
    import sentencepiece

    root = models().get(pair)
    if not root:
        raise ValueError("Установите совместимую локальную модель Argos")
    tok = sentencepiece.SentencePieceProcessor(
        model_file=str(root / "sentencepiece.model")
    )
    engine = ctranslate2.Translator(str(root / "model"), device="cpu")

    def segment(s):
        if not s.strip() or s.lstrip().startswith(("=", "#!")):
            return s
        tokens = tok.encode(s, out_type=str)
        if len(tokens) > 450:
            raise ValueError("Слишком длинный фрагмент, разбейте на строки")
        result = engine.translate_batch([tokens], max_decoding_length=600)[
            0
        ].hypotheses[0]
        if not result or len(result) >= 600:
            raise ValueError("Неполный перевод")
        return tok.decode(result)

    def line_translation(line):
        if line.lstrip().startswith("="):
            return line
        chunks = re.split(r"(\s*(?:https?://\S+|\S+@\S+|`[^`]+`|\b\w+_\w+\b)\s*)", line)
        return "".join(c if i % 2 else segment(c) for i, c in enumerate(chunks))

    if p.suffix.lower() == ".docx":
        from docx import Document
        from docx.oxml.ns import qn

        doc = Document(p)
        for para in doc.element.body.iter(qn("w:p")):
            if any(
                next(para.iter(qn(tag)), None) is not None
                for tag in (
                    "w:fldChar",
                    "w:instrText",
                    "w:hyperlink",
                    "m:oMath",
                    "w:drawing",
                )
            ):
                continue
            texts = list(para.iter(qn("w:t")))
            if "".join(x.text or "" for x in texts).strip().startswith("="):
                continue
            for node in texts:
                original = node.text or ""
                if not original.strip():
                    continue
                translated = line_translation(original.strip())
                replacement = (
                    original.strip() + " / " + translated if bilingual else translated
                )
                node.text = original.replace(original.strip(), replacement, 1)
        doc.save(out)
        Document(out)
        return
    lines = []
    code = False
    for line in p.read_text("utf-8-sig").splitlines():
        if line.strip().startswith("```"):
            code = not code
            lines.append(line)
            continue
        if code or line.lstrip().startswith("="):
            lines.append(line)
            continue
        if bilingual:
            lines.append(line)
        lines.append(line_translation(line))
    if out.suffix == ".docx":
        from docx import Document

        doc = Document()
        for line in lines:
            doc.add_paragraph(line)
        doc.save(out)
        return
    out.write_text("\n".join(lines), "utf8")
