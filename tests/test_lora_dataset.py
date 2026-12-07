"""Tests for RAG LoRA dataset generation from TicketTree fixtures."""

import json
from pathlib import Path

from scripts.prepare_lora_dataset import build_lora_dataset


def test_build_lora_dataset_generates_valid_grounded_and_abstention_pairs(tmp_path: Path) -> None:
    tickets_path = Path(__file__).parent / "fixtures" / "sample_tickets.json"
    train_out = tmp_path / "train.jsonl"
    val_out = tmp_path / "val.jsonl"

    n_train, n_val = build_lora_dataset(tickets_path, train_out, val_out, val_ratio=0.34)
    assert n_train == 1 or n_train == 2
    assert n_train + n_val == 3

    all_rows = [
        json.loads(line)
        for p in (train_out, val_out)
        for line in p.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(all_rows) == 3

    for row in all_rows:
        msgs = row["messages"]
        assert [m["role"] for m in msgs] == ["system", "user", "assistant"]
        target = json.loads(msgs[2]["content"])
        assert "answer" in target and "citations" in target and "abstained" in target
