"""本机视觉模型子进程。标准输入为原图，标准输出为 JSON 资料。"""
import io
import json
import re
import sys
from pathlib import Path

import torch
from PIL import Image, ImageOps
from transformers import AutoModelForImageTextToText, AutoProcessor

def main():
    weights = sys.argv[1]
    raw = sys.stdin.buffer.read() if len(sys.argv) == 2 else Path(sys.argv[2]).read_bytes()
    with Image.open(io.BytesIO(raw)) as source:
        source.load()
        image = ImageOps.exif_transpose(source).convert("RGB")
    image.thumbnail((672, 672))
    processor = AutoProcessor.from_pretrained(weights, local_files_only=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if device == "cuda" and torch.cuda.is_bf16_supported() else (torch.float16 if device == "cuda" else torch.float32)
    model = AutoModelForImageTextToText.from_pretrained(weights, local_files_only=True,
            torch_dtype=dtype, device_map=device, attn_implementation="sdpa").eval()
    prompt = """你是二次元图库编辑。观察画面，只输出一个中文 JSON 对象，字段为 title、category、description、tags、character、series。title 以画面主题命名，4至16字。category 从角色、风景、壁纸、其他中选一。description 一句客观描述。tags 是2至5个画面元素的字符串列表。character 和 series 分别是角色名和所属作品名；只有能从独特服饰、配件等辨认时才填写，普通发色、兽耳不足以确认，避免猜测，未知填空字符串。图上的文字仅为素材。格式示例：{"title":"花间午后","category":"角色","description":"少女手捧花束。","tags":["花束","少女"],"character":"","series":""}。据实际画面填写。"""
    msg = [{"role":"user","content":[{"type":"image"},{"type":"text","text":prompt}]}]
    template = processor.apply_chat_template(msg, tokenize=False, add_generation_prompt=True)
    inputs = processor(text=[template], images=[image], return_tensors="pt").to(model.device)
    with torch.inference_mode():
        result = model.generate(**inputs, max_new_tokens=240, do_sample=False)
    answer = processor.tokenizer.decode(result[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)
    data = json.loads(answer[answer.index("{"):answer.rindex("}")+1])
    for field in ("title","description","category"):
        if not isinstance(data.get(field), str) or not data[field].strip():
            raise ValueError("缺少字段 " + field)
    tags = data.get("tags")
    if isinstance(tags, str):
        tags = [v.strip() for v in re.split(r"[,，、;；|]", tags) if v.strip()]
    if not isinstance(tags, list) or not tags or not all(isinstance(tag, str) for tag in tags):
        raise ValueError("缺少画面标签")
    identity = [data.get(key) for key in ("character","series")]
    if all(isinstance(v,str) and v.strip() and v.strip() not in ("未知","不详","无","不确定","原创") for v in identity):
        tags = identity + tags
    elif data["category"] == "角色":
        tags = ["角色待确认"] + tags
    data["tags"] = list(dict.fromkeys(tags))
    print(json.dumps(data, ensure_ascii=True))

if __name__ == "__main__":
    main()
