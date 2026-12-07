"""LoRA fine-tuning script for Qwen2.5-1.5B-Instruct on TiketRag grounded Q&A JSONL."""

import argparse
import json
from pathlib import Path
from typing import Any

import torch
from peft import LoraConfig, TaskType, get_peft_model
from torch.utils.data import Dataset
from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments


class ChatSFTDataset(Dataset[dict[str, torch.Tensor]]):
    """Tokenizes ChatML JSONL examples with prompt masking."""

    def __init__(self, path: Path, tokenizer: Any, max_length: int, limit: int) -> None:
        self.samples: list[dict[str, torch.Tensor]] = []
        lines = path.read_text(encoding="utf-8").splitlines()[:limit]
        for line in lines:
            row = json.loads(line)
            messages = row["messages"]
            full_text = tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=False
            )
            prompt_text = tokenizer.apply_chat_template(
                messages[:-1], tokenize=False, add_generation_prompt=True
            )
            full_ids = tokenizer(
                full_text, truncation=True, max_length=max_length, return_tensors="pt"
            )["input_ids"][0]
            prompt_len = tokenizer(
                prompt_text, truncation=True, max_length=max_length, return_tensors="pt"
            )["input_ids"].shape[1]

            labels = full_ids.clone()
            labels[: min(prompt_len, labels.shape[0])] = -100
            self.samples.append(
                {
                    "input_ids": full_ids,
                    "attention_mask": torch.ones_like(full_ids),
                    "labels": labels,
                }
            )

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        return self.samples[idx]


def collate_fn(batch: list[dict[str, torch.Tensor]], pad_id: int) -> dict[str, torch.Tensor]:
    max_len = max(item["input_ids"].shape[0] for item in batch)
    input_ids, attn_masks, labels = [], [], []
    for item in batch:
        pad = max_len - item["input_ids"].shape[0]
        input_ids.append(
            torch.cat([item["input_ids"], torch.full((pad,), pad_id, dtype=torch.long)])
        )
        attn_masks.append(
            torch.cat([item["attention_mask"], torch.zeros((pad,), dtype=torch.long)])
        )
        labels.append(torch.cat([item["labels"], torch.full((pad,), -100, dtype=torch.long)]))
    return {
        "input_ids": torch.stack(input_ids),
        "attention_mask": torch.stack(attn_masks),
        "labels": torch.stack(labels),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="LoRA fine-tune Qwen2.5-1.5B-Instruct for RAG.")
    parser.add_argument("--model", default="Qwen/Qwen2.5-1.5B-Instruct")
    parser.add_argument("--train-file", type=Path, default=Path("data/lora_train.jsonl"))
    parser.add_argument("--cache-dir", default="/media/aswin/New Volume1/lmmodel/hf_cache")
    parser.add_argument(
        "--lora-out",
        type=Path,
        default=Path("/media/aswin/New Volume1/lmmodel/models/qwen2.5-1.5b-rag-lora"),
    )
    parser.add_argument(
        "--merged-out",
        type=Path,
        default=Path("/media/aswin/New Volume1/lmmodel/models/qwen2.5-1.5b-rag-merged"),
    )
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--train-limit", type=int, default=48)
    parser.add_argument("--max-length", type=int, default=384)
    parser.add_argument("--lr", type=float, default=2e-4)
    args = parser.parse_args()

    print(f"Loading tokenizer & base model: {args.model}")
    tokenizer = AutoTokenizer.from_pretrained(args.model, cache_dir=args.cache_dir)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    dtype = torch.float32 if not torch.cuda.is_available() else torch.float16
    base_model = AutoModelForCausalLM.from_pretrained(
        args.model,
        cache_dir=args.cache_dir,
        dtype=dtype,
        low_cpu_mem_usage=True,
    )
    base_model.gradient_checkpointing_enable()

    lora_cfg = LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=8,
        lora_alpha=16,
        lora_dropout=0.05,
        target_modules=["q_proj", "v_proj"],
    )
    model = get_peft_model(base_model, lora_cfg)
    model.print_trainable_parameters()

    dataset = ChatSFTDataset(args.train_file, tokenizer, args.max_length, args.train_limit)
    print(f"Loaded {len(dataset)} SFT examples (max_steps={args.max_steps})")

    train_args = TrainingArguments(
        output_dir=str(args.lora_out),
        max_steps=args.max_steps,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=4,
        learning_rate=args.lr,
        logging_steps=1,
        save_strategy="no",
        bf16=False,
        fp16=torch.cuda.is_available(),
        use_cpu=not torch.cuda.is_available(),
        report_to="none",
        dataloader_pin_memory=False,
    )

    trainer = Trainer(
        model=model,
        args=train_args,
        train_dataset=dataset,
        data_collator=lambda b: collate_fn(b, tokenizer.pad_token_id),
    )
    trainer.train()

    args.lora_out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(args.lora_out))
    tokenizer.save_pretrained(str(args.lora_out))
    print(f"Saved LoRA adapter -> {args.lora_out}")

    merged = model.merge_and_unload()
    args.merged_out.mkdir(parents=True, exist_ok=True)
    merged.save_pretrained(str(args.merged_out))
    tokenizer.save_pretrained(str(args.merged_out))
    print(f"Saved merged model -> {args.merged_out}")


if __name__ == "__main__":
    main()
